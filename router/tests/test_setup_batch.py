"""O8 (settings audit 16.11.2026, owner decision): one settings card = one call = one uci commit (setup_batch). Before, the
page saved some cards with two calls; a power cut between them left the card half new, half old. setup_config.save_batch
builds every part with its own validation, merges them (SETUP-FIELDS on a disagreement), passes the guards of every
part under one lock and runs setup_save.lua ONCE. Lua twin: tests/lua/test_monitor_setup.lua (save_batch)."""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

LIB=Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import setup_config as setup


def profiles():
    return [{'id':'a','protocol':'wireguard'},{'id':'b','protocol':'openvpn'}]


class Batch(unittest.TestCase):
    def run_batch(self,parts,inventory=None,writer=b'OK',blocked=None,phase=None,pause=False,status=None):
        runs=[]
        def run(cmd,input=None,**kw):
            runs.append(json.loads(input.decode()));return SimpleNamespace(returncode=0 if writer==b'OK' else 1,stdout=writer)
        inv=inventory or {'profiles':profiles(),'servers':[],'settings':{'lanes_character':''}}
        with patch.object(setup,'control_lock',return_value=nullcontext()),patch.object(setup,'inventory',return_value=inv),\
             patch('rpc_throttle.allow',return_value=True),patch.object(setup.subprocess,'run',side_effect=run),\
             patch.object(setup,'harden_config'),patch('speed_pause.public',return_value={'active':pause}),\
             patch('native_switch.journal_read',return_value={'phase':phase} if phase else {}),\
             patch('configuration_guard.blocked',return_value=blocked),\
             patch('agent.read_json',return_value=status or {}),\
             patch('vendor_observation.current_bindings',return_value={}),patch('vendor_observation.tunnel_identity',return_value=None):
            try:result=setup.save_batch({'parts':parts})
            except ValueError as error:result={'saved':False,'code':str(error)}
        return result,runs

    def test_load_card_is_one_transaction_with_both_parts(self):
        result,runs=self.run_batch([{'method':'setup_probe','args':{'level':4,'boost':True}},
                                    {'method':'setup_response','args':{'metric':'websites','compare':True,'fast_switch':False,'ping_interval':120}}])
        self.assertEqual(result['saved'],True)
        self.assertEqual(len(runs),1,'one setup_save.lua run = one uci commit')
        self.assertEqual(runs[0]['main'],{'probe_level':'4','probe_boost':'1','interval':'15','measure_interval':'45',
                                           'response_metric':'websites','response_compare':'1','fast_switch':'0','ping_interval':'120'})

    def test_history_rules_detect_and_expert_cards(self):
        recovery={'failures':3,'successes':2,'cooldown':60,'min_dwell':60,'return_policy':'hold_reserve','primary_successes':2,'primary_stable':120}
        cases=[
            [{'method':'setup_stats','args':{'mode':'work'}},{'method':'setup_monitor','args':{'interval':10,'checkpoint':900,'probe_limit':16,'planning_enabled':False,'live_log_limit':500,'history_days':3}}],
            [{'method':'setup_recovery','args':dict(recovery,failure_model='consecutive')},{'method':'setup_response','args':{'metric':'icmp-1.1.1.1','server_pick_model':'bayes'}}],
            [{'method':'setup_recovery','args':dict(recovery,flap_model='halflife')},{'method':'setup_detector','args':{'probe_spread':False,'retry_backoff':'fixed'}}],
            [{'method':'setup_recovery','args':dict(recovery,interval=30)},{'method':'setup_system','args':{'source':'a','target':'b','interval':30,'duration':10,'session_loss':True,
              'servers':[{'profile':'a','name':'A','channel':'Main','priority':1,'enabled':True},{'profile':'b','name':'B','channel':'Backup','priority':2,'enabled':True}]}}],
        ]
        for parts in cases:
            result,runs=self.run_batch(parts)
            self.assertEqual(result.get('saved'),True,(parts,result))
            self.assertEqual(len(runs),1)
        self.assertEqual(runs[0]['main']['native_session_loss'],'1');self.assertEqual(runs[0]['main']['recovery_failures'],'3')
        self.assertEqual(len(runs[0]['servers']),2)

    def test_conflict_validation_and_guards_write_nothing(self):
        recovery={'failures':3,'successes':2,'cooldown':60,'min_dwell':60,'return_policy':'hold_reserve','primary_successes':2,'primary_stable':120}
        system={'source':'a','target':'b','interval':10,'duration':10,'session_loss':True,
                'servers':[{'profile':'a','name':'A','channel':'Main','priority':1,'enabled':True},{'profile':'b','name':'B','channel':'Backup','priority':2,'enabled':True}]}
        refused=[
            ([{'method':'setup_recovery','args':dict(recovery,interval=30)},{'method':'setup_system','args':system}],{},'SETUP-FIELDS'),
            ([{'method':'setup_probe','args':{'level':4,'boost':True}},{'method':'setup_response','args':{'metric':'bad'}}],{},'RESPONSE-METRIC-INVALID'),
            ([{'method':'setup_probe','args':{'level':4,'boost':True}},{'method':'setup_probe','args':{'level':3,'boost':True}}],{},'SETUP-FIELDS'),
            ([{'method':'setup_telegram','args':{}}],{},'SETUP-FIELDS'),
            ([{'method':'setup_probe','args':{'level':4,'boost':True},'x':1}],{},'SETUP-FIELDS'),
            ([{'method':'setup_stats','args':{'mode':'work'}},{'method':'setup_monitor','args':{'interval':10,'checkpoint':900,'probe_limit':16,'planning_enabled':False}}],{'blocked':'CONFIG-STOP-AUTO-FIRST'},'CONFIG-STOP-AUTO-FIRST'),
            ([{'method':'setup_probe','args':{'level':4,'boost':True}},{'method':'setup_response','args':{'metric':'websites'}}],{'phase':'APPLYING'},'PROBE-SETTINGS-BUSY'),
            ([{'method':'setup_probe','args':{'level':4,'boost':True}},{'method':'setup_response','args':{'metric':'websites'}}],{'pause':True},'SPEED-BUSY'),
            ([{'method':'setup_recovery','args':recovery},{'method':'setup_system','args':system}],{'status':{'state':'OBSERVING'}},'SETUP-STOP-FIRST'),
        ]
        for parts,options,code in refused:
            result,runs=self.run_batch(parts,**options)
            self.assertEqual((result['saved'],result['code']),(False,code),parts)
            self.assertEqual(runs,[],code+': nothing written')
        for bad in ({},{'parts':[]},{'parts':'x'},{'parts':[1]},{'parts':[{}]*13}):
            with self.assertRaisesRegex(ValueError,'SETUP-FIELDS'):setup.batch_parts(bad)

    def test_lanes_wizard_saves_every_lane_in_one_transaction(self):
        parts=[{'method':'setup_lanes','args':{'lane_id':1,'purpose':'Банк','character':'stable','free_route':0,'check_url':'','priority':2}},
               {'method':'setup_lanes','args':{'lane_id':2,'purpose':'TV','character':'fast','free_route':1,'check_url':'','priority':5}}]
        result,runs=self.run_batch(parts)
        self.assertEqual(result['saved'],True);self.assertEqual(len(runs),1)
        self.assertEqual(runs[0]['main']['lanes_character'],'1:stable 2:fast','each lane sees the previous one')
        self.assertEqual([l['id'] for l in runs[0]['lanes']],['1','2'])

    def test_wizard_probe_level_in_the_same_transaction(self):
        """O8: setup_onboarding takes the optional probe part; the level's interval wins as the former second call did."""
        base={'system':{'defer_pair':True,'source':'','target':'','duration':10,'session_loss':False,'servers':[]},
              'monitor':{'interval':30,'checkpoint':900,'probe_limit':16,'planning_enabled':False},
              'recovery':{'failures':3,'successes':2,'cooldown':60,'min_dwell':60,'return_policy':'hold_reserve','primary_successes':2,'primary_stable':120},
              'speed':{'enabled':False,'auto_new':False,'budget_mib':8,'duration':5,'streams':2,'daily_mib':128,'busy_mbps':2},
              'telegram':{'configure':False},'appearance':{'language':'ru','design':'b','theme':'system'}}
        main=setup.onboarding_payload(dict(base,probe={'level':5,'boost':True}),profiles())['main']
        self.assertEqual((main['probe_level'],main['interval'],main['measure_interval']),('5','10','30'))
        self.assertNotIn('probe_level',setup.onboarding_payload(base,profiles())['main'])
        for bad in ({'level':9,'boost':True},{'level':5}):
            with self.assertRaises(ValueError):setup.onboarding_payload(dict(base,probe=bad),profiles())
        with self.assertRaisesRegex(ValueError,'ONBOARDING-FIELDS'):setup.onboarding_payload(dict(base,other={}),profiles())

    def test_o7_stored_probe_limit_up_to_32_is_kept(self):
        """O7: a stored 17..32 (inventory and the monitor read up to 32) is saved back as it is, never refused or lowered."""
        for value in (1,16,17,24,32):
            self.assertEqual(setup.monitor_payload({'interval':10,'checkpoint':900,'probe_limit':value,'planning_enabled':False})['main']['probe_limit'],str(value))
        for value in (0,33):
            with self.assertRaisesRegex(ValueError,'SETUP-RANGE'):setup.monitor_payload({'interval':10,'checkpoint':900,'probe_limit':value,'planning_enabled':False})

    def test_o2_page_language_is_the_telegram_language(self):
        """O2: setup_appearance {language} writes appearance_language (read by telegram_report.py / lua/telegram.lua)."""
        runs=[]
        def run(cmd,input=None,**kw):
            runs.append(json.loads(input.decode()));return SimpleNamespace(returncode=0,stdout=b'OK')
        with patch.object(setup,'control_lock',return_value=nullcontext()),patch('rpc_throttle.allow',return_value=True),\
             patch.object(setup.subprocess,'run',side_effect=run),patch.object(setup,'harden_config'):
            self.assertEqual(setup.save({'language':'en'},'appearance')['saved'],True)
            for bad in ({},{'language':'de'},{'language':'en','x':1}):
                with self.assertRaisesRegex(ValueError,'SETUP-FIELDS'):setup.save(bad,'appearance')
        self.assertEqual(runs,[{'main':{'appearance_language':'en'},'servers':[]}])
        listed=json.loads((LIB.parents[1]/'share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertEqual(listed['setup_appearance'],{'language':''});self.assertIn('probe',listed['setup_onboarding'])
        self.assertIn("'setup_appearance'",(LIB/'agent.py').read_text(encoding='utf-8'))
        acl=json.loads((LIB.parents[1]/'share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text(encoding='utf-8'))['luci-app-homensai-vpn']
        self.assertIn('setup_appearance',acl['write']['ubus']['homensai-vpn'])
        for reader in ('telegram_report.py','lua/telegram.lua'):
            self.assertIn('appearance_language',(LIB/reader).read_text(encoding='utf-8'),reader)

    def test_wiring(self):
        listed=json.loads((LIB.parents[1]/'share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertEqual(listed['setup_batch'],{'parts':[]})
        acl=json.loads((LIB.parents[1]/'share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text(encoding='utf-8'))['luci-app-homensai-vpn']
        self.assertIn('setup_batch',acl['write']['ubus']['homensai-vpn']);self.assertNotIn('setup_batch',acl['read']['ubus']['homensai-vpn'])
        dispatcher=(LIB.parents[1]/'libexec/rpcd/homensai-vpn').read_text(encoding='utf-8')
        self.assertIn('call:setup_batch:2',dispatcher)
        self.assertIn("'setup_batch'",(LIB/'lua/rpc.lua').read_text(encoding='utf-8').split('M.FORWARD')[0])
        self.assertIn("if method=='setup_batch':",(LIB/'agent.py').read_text(encoding='utf-8'))


if __name__=='__main__':
    unittest.main()
