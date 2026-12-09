# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_indep.json: the shared cases of -73 indep (owner 24.11 ~15:15: «если я в GL вообще выключу VPN,
мы сможем полностью, чтобы наш VPN работал без GL?» - private/ownvpn/INDEP-73.ru.md). PURE function calls {fn, args} of the Python
reference; tests/ov_driver_indep.lua replays them on the Lua twin, test_ov_indep.py compares:
  import_gl of the stand-like GL data (gen_ov_cases_f6.STAND) with GL's VPN switched off entirely (every rule and the global switch '0'),
  with only the WireGuard pair rule off, and with GL's VPN config deleted; ov_import.own_lists / compare / diff_any / diff_key /
  merge_new / known_names (the module's own copy vs GL now: more servers, another account, fewer servers, more OpenVPN hosts, a changed
  lane list, a new GL client, GL empty); ov_plan.rules_on / rules_text / gl_backup / gl_off_steps / gl_restore_steps / gl_taken /
  gl_drift / gl_take_state / gl_diff with the new taken item «rules» (every GL VPN rule switched off).
Run: python router/ownvpn/tests/gen_ov_cases_indep.py   (rewrites ov_cases_indep.json; review the diff)."""
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import gen_ov_cases_f6 as F  # noqa: E402
import ov_import  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_uci  # noqa: E402

STAND = F.STAND
CONF = '/etc/homensai-ov'


def rp_all_off(text):
    """GL's VPN switched off entirely: the global switch and every rule '0'."""
    return text.replace("enabled='1'", "enabled='0'")


def rp_rule_off(text, rule):
    return text.replace("route_policy.%s.enabled='1'" % rule, "route_policy.%s.enabled='0'" % rule)


OFF = dict(STAND, route_policy=rp_all_off(STAND['route_policy']))
WG_OFF = dict(STAND, route_policy=rp_rule_off(STAND['route_policy'], 'anon_rule_3'))  # only the WireGuard pair rule off
DELETED = dict(STAND, route_policy='', wireguard='', ovpnclient='', ovpn_lists={}, ovpn_profiles={}, ovpn_auth={}, lane_lists={})
NO_RULES = dict(STAND, route_policy=G.show('route_policy', [('global', 'policy', [('enabled', '0')])]))

RAW, SSEC = ov_import.import_gl(STAND)
STORED = copy.deepcopy(RAW)  # the module's copy: the lane lists point at their copies under <conf>/lists
LISTS = ov_import.own_lists(STORED, STAND['lane_lists'], CONF)
OWN = dict(LISTS)

# GL now, variants (the copy is STORED / SSEC)
MORE = dict(STAND, wireguard=STAND['wireguard'] + G.show('wireguard', [
    G.peer('peer_2090', '10004', 'de1090.nordvpn.com', '203.0.113.90:51820', 'pub2090', G.PRIV_A)]))
OTHER_KEY = dict(STAND, wireguard=STAND['wireguard'] + G.show('wireguard', [
    G.peer('peer_2091', '10004', 'de1091.nordvpn.com', '203.0.113.91:51820', 'pub2091', G.PRIV_B)]))
LESS = dict(STAND, wireguard='\n'.join(l for l in STAND['wireguard'].split('\n') if 'peer_2077' not in l) + '\n')
OV_MORE = dict(STAND, ovpn_lists=dict(STAND['ovpn_lists'], anon_rule_4=STAND['ovpn_lists']['anon_rule_4'] + '40354_2099\n'),
               ovpnclient=STAND['ovpnclient'] + G.show('ovpnclient', [
                   ('40354_2099', 'clients', [('group_id', '40354'), ('client_id', '2099'), ('name', 'de1099.nordvpn.com.udp'),
                                              ('path', F.PATH % 'de1099.nordvpn.com')])]),
               ovpn_profiles=dict(STAND['ovpn_profiles'], **{'40354_2099': F.nord('de1099.nordvpn.com', '203.0.113.99')}))
LIST_NEW = dict(STAND, lane_lists=dict(STAND['lane_lists'], **{'/etc/domain_mac_list/dst_net8065': 'caixabank.es\nsantander.es\n'}))
NEW_CLIENT = dict(STAND, network=STAND['network'] + G.show('network', [
    ('wgclient3', 'interface', [('proto', 'wgclient'), ('config', 'peer_2048')])]),
    route_policy=STAND['route_policy'] + G.show('route_policy', [
        ('anon_rule_5', 'rule', [('enabled', '0'), ('via', 'wgclient3'), ('to_type', 'ipset'), ('to', 'dst_net77'),
                                 ('to_list_external', '/etc/domain_mac_list/dst_net77')])]))
VARIANTS = {'same': STAND, 'more': MORE, 'other_key': OTHER_KEY, 'less': LESS, 'ov_more': OV_MORE, 'list_new': LIST_NEW,
            'new_client': NEW_CLIENT, 'off': OFF, 'empty': DELETED}

FNS = []


def fn(name, *args):
    FNS.append({'fn': name, 'args': list(args)})


# ---- the import: «enabled» in GL never decides what the module may use -------------------------------------------------------
fn('import.gl', STAND)
fn('import.gl', OFF)          # GL's VPN off entirely: the same channels (GL order), every rule named VPN-OWN-172
fn('import.gl', WG_OFF)       # the WireGuard pair rule off: the enabled OpenVPN pair rule first (primary), WG the second member
fn('import.gl', DELETED)      # GL's VPN config deleted: nothing (the copy stays: VPN-OWN-171 in ov_main)
fn('import.gl', NO_RULES)
fn('import.list_paths', OFF)
fn('import.lane_paths', OFF)
fn('import.wg_list_paths', OFF)
# ---- the module's own copy ------------------------------------------------------------------------------------------------------
fn('import.own_lists', copy.deepcopy(RAW), STAND['lane_lists'], CONF)
fn('import.own_lists', copy.deepcopy(RAW), {}, CONF)                                      # GL gave no list: GL paths kept
fn('import.own_lists', copy.deepcopy(RAW), STAND['lane_lists'], '/tmp/x/')                # trailing slash
fn('import.own_lists', copy.deepcopy(STORED), LIST_NEW['lane_lists'], CONF)               # again: GL's path stays the source
for name, texts in sorted(VARIANTS.items()):
    fresh, fsec = ov_import.import_gl(texts)
    fn('import.compare', STORED, fresh, OWN, texts.get('lane_lists'))
    fn('import.merge_new', STORED, SSEC, fresh, fsec)
fn('import.compare', None, STORED, None, None)
fn('import.compare', STORED, STORED, {}, {})
fn('import.merge_new', STORED, SSEC, {}, {})
fn('import.known_names', G.model_of(0))
fn('import.known_names', {'servers': [{'id': 's1', 'host': '198.51.100.12', 'host_name': 'de1402.nordvpn.com'},
                                      {'id': 's2', 'host': 'pool.example', 'host_name': 'x'}, {'id': 's3'}]})
for d in ({'new': 2, 'usable': 1, 'gone': 3, 'tunnels_new': ['wgclient3'], 'tunnels_gone': [], 'lists': ['dst_net8065']},
          {'new': 0, 'usable': 0, 'gone': 0, 'tunnels_new': [], 'tunnels_gone': [], 'lists': []}):
    fn('import.diff_key', d)
    fn('import.diff_any', d)
# ---- GL's VPN off entirely: the item «rules» ------------------------------------------------------------------------------------
RP_SECS = ov_uci.parse_show(STAND['route_policy'])[0]
GL21_SECS = ov_uci.parse_show("route_policy.@rule[0]=rule\nroute_policy.@rule[0].enabled='1'\nroute_policy.@rule[1]=rule\n"
                              "route_policy.@rule[1].enabled='0'\nroute_policy.bad;name=rule\nroute_policy.global=global\n"
                              "route_policy.global.enabled='1'\n")[0]
fn('plan.rules_on', RP_SECS)
fn('plan.rules_on', GL21_SECS)
fn('plan.rules_on', [])
fn('plan.rules_text', ['@rule[0]', 'anon_rule_3', 'bad;x', '@rule[1000]'], '0')
fn('plan.rules_text', [], '1')
NET = ov_uci.parse_show(STAND['network'])[0]
RTP = {'enabled': '1', 'booted': True}
for rules in (ov_plan.rules_on(RP_SECS), [], None):
    b = ov_plan.gl_backup(NET, ['K10vpn-client', 'S95vpn-client'], ['wgclient2', 'ovpnclient3'], True, RTP, rules)
    fn('plan.gl_backup', NET, ['K10vpn-client', 'S95vpn-client'], ['wgclient2', 'ovpnclient3'], True, RTP, rules)
    fn('plan.gl_off_steps', b)
    fn('plan.gl_restore_steps', b, None, False)
    fn('plan.gl_taken', b)
    for facts in ({'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': []},
                  {'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': ['anon_rule_0']},
                  {'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': None},
                  {'hotplug': True, 'links': ['S95vpn-client'], 'rp': '1', 'booted': True,
                   'auto': {'wgclient1': None, 'wgclient2': None, 'ovpnclient1': None, 'ovpnclient2': None, 'ovpnclient3': None},
                   'names': ['ovpnclient1', 'ovpnclient2', 'ovpnclient3', 'wgclient1', 'wgclient2'],
                   'rules_on': list(reversed(rules or []))},
                  # owner 24.11 18:45: GL's VPN back to life - a client's autostart back (absent = on) and a client up
                  {'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': [],
                   'auto': {'wgclient1': '0', 'wgclient2': None}, 'names': ['wgclient1', 'wgclient2'], 'up': ['wgclient1', 'bad;x']},
                  # Nano a73-netrules X1: GL wrote its uci network VPN rules again (drift 'netrules' only for a copy that took GL's VPN)
                  {'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': [], 'netrules': ['vpn_block_lan_leak']},
                  {'hotplug': False, 'links': [], 'rp': '0', 'booted': False, 'rules_on': [], 'netrules': []}):
        fn('plan.gl_drift', b, facts)
        fn('plan.gl_take_state', b, facts)
        fn('plan.gl_diff', b, facts)
# Nano indep p3 X3: the return checks that @rule[n] still goes through the same GL client before switching it on
fn('plan.rules_via', RP_SECS)
fn('plan.rules_via', GL21_SECS)
VIA = ov_plan.rules_via(RP_SECS)
fn('plan.rules_on_script', ov_plan.rules_on(RP_SECS), VIA)
fn('plan.rules_on_script', ['@rule[0]', 'bad;x'], {'@rule[0]': 'wgclient1;reboot', 'bad;x': 'wgclient1'})
BV = ov_plan.gl_backup(NET, [], [], True, RTP, ov_plan.rules_on(RP_SECS), VIA)
fn('plan.gl_backup', NET, [], [], True, RTP, ov_plan.rules_on(RP_SECS), VIA)
fn('plan.gl_restore_steps', BV, None, False)
# stage V -72e Н4: the lane-only tunnels are never waited for at enable / boot; a copy of an older build is refreshed at the enable
fn('model.lane_devs', STORED)
fn('model.lane_devs', G.model_of(0))
fn('import.store_stale', STORED)
fn('import.store_stale', dict(STORED, store={'schema': ov_import.STORE_SCHEMA, 'how': 'import', 't': 1}))
fn('import.store_stale', dict(STORED, store={'schema': 1, 'how': 'import', 't': 1}))
fn('import.store_stale', None)
FB = {'rules_on': ['@rule[0]'], 'auto': {'wgclient1': '0', 'wgclient2': None}, 'names': ['wgclient2', 'wgclient1'], 'up': ['wgclient1', 'x;y']}
for item in ('auto', 'clients', 'rules', 'rtp', 'hotplug', 'netrules'):
    fn('plan.gl_heal_cmd', item, BV, FB)
fn('plan.gl_heal_cmd', 'clients', BV, {})
fn('plan.gl_heal_steps', ['hotplug', 'links', 'rules', 'rtp'])
fn('plan.gl_heal_steps', ['rules'])
fn('plan.gl_heal_steps', ['netrules', 'marker'])
fn('plan.gl_ovpn_returns', BV)  # a12-73 stand: GL's OpenVPN client back -> ours stop first
fn('plan.gl_ovpn_returns', dict(BV, up=['wgclient1'], clients=[{'iface': 'wgclient1', 'auto': None}, {'iface': 'ovpnclient1', 'auto': '0'}]))
fn('plan.gl_ovpn_returns', dict(BV, up=[], clients=[{'iface': 'ovpnclient2', 'auto': None}]))
for n in ('vpn_block_lan_leak', 'vpn_block_guest_leak', 'novpn_to_main', 'main_static_net', 'vpn_leak_block', 'rt_wgclient1', 'vpn_block_x;y_leak', 'vpn_block__leak'):
    fn('plan.netrule_sec', n)
# F80-1: the carriers of the LAN and the return's step «GL's way for the LAN is built»; F80-2: the second hand-off after a rolled-back return,
# GL's client ip rules left in the kernel
fn('plan.rules_lan', RP_SECS)
fn('plan.rules_lan', [{'.type': 'rule', '.name': 'anon_rule_0', 'enabled': '1', 'via': 'wgclient2'},
                      {'.type': 'rule', '.name': 'x', 'enabled': '0', 'via': 'wgclient1'},
                      {'.type': 'rule', '.name': 'y', 'enabled': '1', 'via': 'eth0;x'},
                      {'.type': 'rule', '.name': 'anon_rule_1', 'enabled': '1', 'via': 'ovpnclient3', 'to_type': 'ipset', 'to': 'dst_net8065'}])
BL = ov_plan.gl_backup(NET, [], ['ovpnclient3'], True, RTP, ov_plan.rules_on(RP_SECS), VIA, True, ['wgclient2'])
fn('plan.gl_backup', NET, [], ['ovpnclient3'], True, RTP, ov_plan.rules_on(RP_SECS), VIA, True, ['wgclient2'])
for b in (BL, BV, dict(BL, lan=['bad;x', 'wgclient2']), dict(BL, lan=[], rules_via={'@rule[0]': 'x;y'}), {}, dict(BL, rtp=None)):
    fn('plan.gl_carriers', b)
    for args in ((None, '/var/run/homensai-ov/gl-path'), ({'ipt_present': True}, '/var/run/homensai-ov/gl-path'), ({}, '/tmp/a;b'), ({}, None)):
        fn('plan.gl_path_step', b, *args)
for intr in (False, True):
    fn('plan.gl_restore_steps', BL, {'ipt_present': True}, intr, '/var/run/homensai-ov/gl-path')
fn('plan.gl_off_steps', BL, False)
fn('plan.gl_off_steps', BL, True)
for x in ('ready=1 seconds=4 late= miss=\n', 'ready=0 seconds=80 late=wgclient2 miss=wgclient2:table,firewall\n', 'ready=2 seconds=1 late= miss=', '', None,
          'ready=1 seconds=4 late=; miss='):
    fn('plan.gl_path_read', x)
LS = [{'.name': 'wgclient2', 'proto': 'wgclient', 'ip4table': '1002'}, {'.name': 'ovpnclient3', 'proto': 'ovpnclient', 'ip4table': '1013'},
      {'.name': 'x;y', 'proto': 'wgclient', 'ip4table': '1003'}, {'.name': 'wgclient1', 'proto': 'static', 'ip4table': '1001'},
      {'.name': 'wgclient4', 'proto': 'wgclient', 'ip4table': '5201'}, {'.name': 'wgclient5', 'proto': 'wgclient', 'ip4table': 'main'}]
RT = ('0:\tfrom all lookup local\n5290:\tfrom all iif br-lan lookup 5201\n6000:\tfrom all fwmark 0xc000/0xf000 lookup 1013\n'
      '6000:\tfrom all fwmark 0x2000/0xf000 lookup 1002 \n6000:\tfrom all fwmark 0x2000/0xf000 lookup 1002\n'
      '6000:\tfrom all fwmark 0x8000/0xf000 lookup main\n6000:\tfrom all fwmark 0x1000/0xf000 lookup 1001\n'
      '6001:\tfrom all fwmark 0x2000/0xf000 lookup 1002\n6000:\tfrom all fwmark 0x2000/0xff00 lookup 1002\n'
      '10000:\tfrom 10.5.0.2 lookup 1002\n32766:\tfrom all lookup main\n')
fn('plan.gl_client_tables', LS)
for tb in (['1002', '1013'], ['1002'], [], None):
    fn('plan.gl_rules_left', RT, tb)
fn('plan.gl_rules_left', None, ['1002'])
for left in (['0x2000 1002', '0xc000 1013'], ['0x2000 1002;x', '0x2000 5201'], [], None):
    fn('plan.gl_drift', BL, {'iprules': left})
    fn('plan.gl_heal_cmd', 'iprules', BL, {'iprules': left})
fn('plan.gl_drift', {'schema': 1, 'clients': [], 'links': [], 'up': []}, {'iprules': ['0x2000 1002']})
fn('plan.gl_heal_cmd', 'clients', BL, {'up': ['wgclient2', 'ovpnclient3', 'ovw1']})


def call(f, args):
    mods = {'import': ov_import, 'plan': ov_plan, 'model': ov_model}
    mod, name = f.split('.', 1)
    fnc = {'import.gl': ov_import.import_gl, 'import.list_paths': ov_import.ovpn_list_paths,
           'import.lane_paths': ov_import.lane_list_paths, 'import.wg_list_paths': ov_import.wg_list_paths}.get(f)
    fnc = fnc or getattr(mods[mod], name)
    r = fnc(*args)
    if f == 'plan.gl_heal_cmd':
        return list(r)
    if f == 'import.own_lists':
        return [args[0], r]  # the model is changed in place: both are the answer
    return list(r) if isinstance(r, tuple) else r


def build():
    return {'_about': 'Shared cases of -73 indep (the module runs from its own copy; GL VPN off entirely). Generated by '
                      'gen_ov_cases_indep.py - do not edit by hand.',
            'fns': [dict(c, out=call(c['fn'], copy.deepcopy(c['args']))) for c in FNS]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_indep.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                              encoding='utf-8', newline='\n')
    print('ov_cases_indep.json: %d functions' % len(data['fns']))
