# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-18 part B: setup_lanes (setup_config.lanes_payload) - the per-lane settings of the wizard «Архитектура полос»:
section lane_<id> (purpose, free_route 0/1/2, check_url, priority), the character in main.lanes_character, a Stable lane's
free route only with the explicit confirmation; setup_save.lua writes and reads back the section; inventory.lua lists it."""
import json
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import setup_config as S  # noqa: E402


class Payload(unittest.TestCase):
    def test_valid(self):
        p=S.lanes_payload({'lane_id':3,'purpose':'Банк','character':'stable','free_route':0,'check_url':'','priority':1},'5:fast 3:normal')
        self.assertEqual(p,{'main':{'lanes_character':'5:fast 3:stable'},'servers':[],
                            'lanes':[{'id':'3','purpose':'Банк','free_route':'0','check_url':'','priority':'1'}]})
        p=S.lanes_payload({'lane_id':5,'character':'normal','free_route':2,'check_url':'https://video.example.com/x?y=1'},'5:fast 3:stable')
        self.assertEqual(p['main'],{'lanes_character':'3:stable'},'normal = absent from the list')
        self.assertEqual(p['lanes'][0]['free_route'],'2');self.assertEqual(S.lanes_payload({'lane_id':7},'')['main'],{},'character untouched')

    def test_stable_needs_confirmation(self):
        for args,text in (({'lane_id':3,'free_route':1},'3:stable'),({'lane_id':3,'character':'stable','free_route':2},'')):
            with self.assertRaisesRegex(ValueError,'^LANE-FREE-ROUTE-STABLE-CONFIRM$'):S.lanes_payload(args,text)
        self.assertEqual(S.lanes_payload({'lane_id':3,'free_route':1,'confirm_stable':True},'3:stable')['lanes'][0]['free_route'],'1')
        self.assertEqual(S.lanes_payload({'lane_id':3,'free_route':0},'3:stable')['lanes'][0]['free_route'],'0','by the rules: no confirmation')

    def test_refused(self):
        bad=[None,[],{},{'lane_id':0},{'lane_id':True},{'lane_id':1,'x':1},{'lane_id':1,'purpose':'x'*41},{'lane_id':1,'purpose':'a\nb'},
             {'lane_id':1,'free_route':3},{'lane_id':1,'free_route':True},{'lane_id':1,'priority':10},{'lane_id':1,'character':'slow'}]
        for a in bad:
            with self.assertRaisesRegex(ValueError,'^LANE-SETTINGS-INVALID$'):S.lanes_payload(a,'')
        for url in ('ftp://x','https://','https://a b','javascript:alert(1)','https://x/'+'y'*200):
            with self.assertRaisesRegex(ValueError,'^LANE-CHECK-URL-INVALID$'):S.lanes_payload({'lane_id':1,'check_url':url},'')

    def test_wiring(self):
        save=(LIB/'setup_save.lua').read_text(encoding='utf-8');inv=(LIB/'inventory.lua').read_text(encoding='utf-8')
        self.assertIn("local section='lane_'..row.id",save);self.assertIn("fresh:get('homensai_vpn','lane_'..row.id,key)",save)
        self.assertIn("uci:foreach('homensai_vpn','lane'",inv);self.assertIn('main.lanes_config=lanes_config',inv)
        acl=json.loads((HERE.parent/'files/usr/share/rpcd/acl.d/luci-app-homensai-vpn.json').read_text())['luci-app-homensai-vpn']
        self.assertIn('setup_lanes',acl['write']['ubus']['homensai-vpn']);self.assertNotIn('setup_lanes',acl['read']['ubus']['homensai-vpn'])
        self.assertIn("'setup_lanes':'lanes'",(LIB/'agent.py').read_text(encoding='utf-8'))


if __name__=='__main__':
    unittest.main()
