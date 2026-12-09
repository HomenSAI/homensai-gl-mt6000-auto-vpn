"""Writes ext_g1_cases.json: the shared cases of the external-cause groups B (ext_isp), G (ext_devices), F (ext_sites).
Each case: module, now, events (fed to observe in order on new_state()), expect [[code, confidence]] (the hand-written
oracle) and findings (the full Python output, which the Lua twin must reproduce byte-for-byte after canonical encoding).
run: python router/tests/gen_ext_g1_cases.py   (the test fails when the file is stale)."""
import importlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
NOW=10000


def p(t,**kw):
    e={'kind':'pass','t':t,'status':kw.pop('status',{}),'health':kw.pop('health',None),'picked':kw.pop('picked',None),
       'wan_ok':kw.pop('wan_ok',True),'auth_recent':kw.pop('auth_recent',None),'settings':{}}
    assert not kw,kw
    return e


def chk(t,kind,host,verdict):
    return {'kind':'check_result','t':t,'step':{'n':1,'kind':kind,'tunnel_id':1,'profile':'p','host':host,'provider':'nordvpn','at':t},
            'verdict':verdict}


WAN_DOWN={'wan_diagnosis':{'code':'WAN-DOWN','evidence':{'link':'down','underlay':'fail'}}}
DPI_HEALTH={'servers':{
    'de1.example':{'protocol':'wireguard','evidence':{'WG-SERVER-SILENT':{'count':2,'last':9800}},'last_ok':None,'last_fail':9800},
    'de2.example':{'protocol':'wireguard','evidence':{'WG-SERVER-SILENT':{'count':1,'last':9700}},'last_ok':5000,'last_fail':9700},
    'de9.example':{'protocol':'openvpn','evidence':{},'last_ok':9900,'last_fail':None}}}
ROW_DNS_OK={'id':'wgclient1','role':'primary','https_success':3,'dns_ok':True}
ROW_DNS_BAD={'id':'wgclient1','role':'primary','https_success':0,'dns_ok':False}
ACC={'account':'nordvpn','openvpn':1,'sessions':1,'other':0,'used':1,'limit':10}
AUTH=[{'t':8500,'host':'de11.example'},{'t':9000,'host':'de12.example'},{'t':9400,'host':'de13.example'}]


def probe_row(a,b,c):
    return {'id':'wgclient1','probe_checks':[{'target':'one.one.one.one','result':a},{'target':'dns.google','result':b},
                                             {'target':'dns.quad9.net','result':c}]}


def health_with(extra):
    h=json.loads(json.dumps(DPI_HEALTH));h['servers'].update(extra);return h


CASES=[
    # ---- B: ISP / WAN
    ('isp','b1_wan_down_hides_dpi',[p(t,wan_ok=False,status=WAN_DOWN,health=DPI_HEALTH) for t in (9900,9950,9990)],
     [['ISP-NO-INTERNET','high']]),
    ('isp','b1_single_blip_negative',[p(9900),p(9950),p(9990,wan_ok=False)],[]),
    ('isp','b2_dns_split',[p(t,status={'wan_dns':{'plain':'fail'},'profiles':[ROW_DNS_OK]}) for t in (9800,9900,9990)],
     [['ISP-DNS-BROKEN','medium']]),
    ('isp','b2_both_fail_negative',[p(t,status={'wan_dns':{'plain':'fail'},'profiles':[ROW_DNS_BAD]}) for t in (9800,9900,9990)],[]),
    ('isp','b2_plain_recovered_negative',[p(9700,status={'wan_dns':{'plain':'fail'},'profiles':[ROW_DNS_OK]}),
                                          p(9800,status={'wan_dns':{'plain':'fail'},'profiles':[ROW_DNS_OK]}),
                                          p(9900,status={'wan_dns':{'plain':'fail'},'profiles':[ROW_DNS_OK]}),
                                          p(9990,status={'wan_dns':{'plain':'ok'},'profiles':[ROW_DNS_OK]})],[]),
    ('isp','b3_health_wg_silent_ovpn_ok',[p(9990,health=DPI_HEALTH)],[['ISP-BLOCKS-VPN-PROTOCOLS','medium']]),
    ('isp','b3_check_mode',[chk(9700,'wireguard','a.example','silent'),chk(9705,'wireguard','b.example','no_connect'),
                            chk(9710,'wireguard','c.example','silent'),chk(9740,'openvpn','d.example','ok'),
                            chk(9770,'openvpn','e.example','ok')],[['ISP-BLOCKS-VPN-PROTOCOLS','high']]),
    ('isp','b3_another_wg_answered_negative',[p(9990,health=health_with({'de3.example':{'protocol':'wireguard','evidence':{},'last_ok':9950}}))],[]),
    ('isp','b3_no_openvpn_ok_negative',[p(9990,health=health_with({'de9.example':{'protocol':'openvpn','evidence':{},'last_ok':100}}))],[]),
    ('isp','b3_one_wg_host_noise_negative',[chk(9700,'wireguard','a.example','silent'),chk(9730,'wireguard','a.example','silent'),
                                            chk(9760,'openvpn','d.example','ok')],[]),
    ('isp','b4_loss_gw_and_far',[p(t,status={'wan_quality':{'gw':{'sent':10,'lost':3,'rtt_ms':50},'far':{'sent':10,'lost':3,'rtt_ms':80}}})
                                 for t in (9700,9800,9900)],[['ISP-LOSS-LATENCY','high']]),
    ('isp','b4_gateway_fine_negative',[p(t,status={'wan_quality':{'gw':{'sent':10,'lost':0,'rtt_ms':20},'far':{'sent':10,'lost':5,'rtt_ms':300}}})
                                       for t in (9700,9800,9900)],[]),
    ('isp','b5_mtu_two_channels',[p(t,status={'profiles':[{'id':'wgclient1','mtu_check':{'state':'black-hole'}},
                                                         {'id':'ovpnclient2','mtu_check':{'state':'black-hole'}}]}) for t in (9500,9900)],
     [['ISP-MTU-BLACK-HOLE','medium']]),
    ('isp','b5_one_channel_negative',[p(t,status={'profiles':[{'id':'wgclient1','mtu_check':{'state':'black-hole'}},
                                                             {'id':'ovpnclient2','mtu_check':{'state':'ok'}}]}) for t in (9500,9900)],[]),
    ('isp','b6_portal_hides_dns',[p(t,status={'wan_dns':{'plain':'fail'},'profiles':[{'id':'wgclient1','dns_ok':True,
                                  'probe_checks':[{'target':'dns.google','result':'http-error','trust':'portal-redirect'}]}],
                                  'wan_diagnosis':{'evidence':{'portal':'yes','link':'up'}}}) for t in (9800,9900,9990)],
     [['ISP-CAPTIVE-PORTAL','high']]),
    ('isp','b7_ntp_blocked',[p(t,picked={'code':'SERVER-CHECK-CLOCK-UNSYNCED'},status={'profiles':[{'id':'wgclient1','https_success':3}]})
                             for t in (9000,9500,9990)],[['ISP-NTP-BLOCKED','medium']]),
    ('isp','b7_no_https_negative',[p(t,picked={'code':'SERVER-CHECK-CLOCK-UNSYNCED'},status={'profiles':[{'id':'wgclient1','https_success':0}]})
                                   for t in (9000,9500,9990)],[]),
    ('isp','b7_synced_again_negative',[p(9000,status={'clock_synced':False,'profiles':[ROW_DNS_OK]}),
                                       p(9990,status={'clock_synced':True,'profiles':[ROW_DNS_OK]})],[]),
    # ---- G: other devices on the account
    ('devices','g1_account_busy',[p(9990,picked={'accounts':[ACC]},auth_recent=AUTH)],[['ACCOUNT-BUSY-OTHER-DEVICES','medium']]),
    ('devices','g1_long_many_hosts_high',[p(9990,picked={'accounts':[ACC]},auth_recent=AUTH+[{'t':9800,'host':'de14.example'},{'t':8300,'host':'de11.example'}])],
     [['ACCOUNT-BUSY-OTHER-DEVICES','high']]),
    ('devices','g1_near_limit_is_a2_negative',[p(9990,picked={'accounts':[dict(ACC,used=9)]},auth_recent=AUTH)],[]),
    ('devices','g1_reaccepted_is_rate_limit_negative',[p(9990,picked={'accounts':[ACC]},auth_recent=AUTH,
                                                         health={'servers':{'de12.example':{'protocol':'openvpn','last_ok':9100}}})],[]),
    ('devices','g1_short_burst_negative',[p(9990,picked={'accounts':[ACC]},auth_recent=[{'t':9900,'host':'a.example'},
                                                                                       {'t':9907,'host':'b.example'},{'t':9914,'host':'c.example'}])],[]),
    ('devices','g1_no_budget_negative',[p(9990,auth_recent=AUTH)],[]),
    # ---- F: sites and probe targets
    ('sites','f2_noisy_target',[p(t,status={'profiles':[probe_row('timeout','ok','ok')]}) for t in (9700,9800,9900,9990)],
     [['PROBE-TARGET-NOISY','medium']]),
    ('sites','f2_all_targets_fail_negative',[p(t,status={'profiles':[probe_row('timeout','timeout','tls-error')]}) for t in (9700,9800,9900,9990)],[]),
    ('sites','f2_single_blip_negative',[p(9700,status={'profiles':[probe_row('timeout','ok','ok')]})]+
     [p(t,status={'profiles':[probe_row('ok','ok','ok')]}) for t in (9800,9900,9990)],[]),
    ('sites','f1_site_blocks_vpn',[p(9900,status={'site_checks':[{'site':'shop.example','via':'direct','ok':True},
                                                                 {'site':'shop.example','via':'vpn','server':'de1.example','ok':False},
                                                                 {'site':'shop.example','via':'vpn','server':'nl2.example','ok':False},
                                                                 {'site':'news.example','via':'vpn','server':'de1.example','ok':True}]})],
     [['SITE-BLOCKS-VPN','medium']]),
    ('sites','f1_one_server_negative',[p(9900,status={'site_checks':[{'site':'shop.example','via':'direct','ok':True},
                                                                     {'site':'shop.example','via':'vpn','server':'de1.example','ok':False},
                                                                     {'site':'shop.example','via':'vpn','server':'nl2.example','ok':True},
                                                                     {'site':'news.example','via':'vpn','server':'de1.example','ok':True}]})],[]),
    ('sites','f1_tunnel_down_negative',[p(9900,status={'site_checks':[{'site':'shop.example','via':'direct','ok':True},
                                                                      {'site':'shop.example','via':'vpn','server':'de1.example','ok':False},
                                                                      {'site':'shop.example','via':'vpn','server':'nl2.example','ok':False},
                                                                      {'site':'news.example','via':'vpn','server':'de1.example','ok':False}]})],[]),
]


def build():
    out=[]
    for module,name,events,expect in CASES:
        mod=importlib.import_module('ext_'+module)
        state=mod.new_state()
        for e in events:mod.observe(state,e)
        findings=mod.detect(state,NOW)
        got=[[f['code'],f['confidence']] for f in findings]
        assert got==expect,(name,got,expect)
        out.append({'name':name,'module':module,'now':NOW,'events':events,'expect':expect,'findings':findings})
    return {'_comment':'Generated by gen_ext_g1_cases.py (do not edit): ext_isp / ext_devices / ext_sites, Python == Lua.','cases':out}


def text():
    return json.dumps(build(),ensure_ascii=False,indent=1,sort_keys=True)+'\n'


if __name__=='__main__':
    (HERE/'ext_g1_cases.json').write_text(text(),encoding='utf8',newline='\n')
    print('EXT-G1-CASES',len(CASES))
