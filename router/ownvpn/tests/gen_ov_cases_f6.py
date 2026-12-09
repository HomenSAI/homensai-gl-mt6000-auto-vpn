# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_f6.json: the shared cases of a12-72e Ф6 - OpenVPN in the own module on the REAL GL 4.11
data and the owner's scenario (б) «переходы между каналами» WG <-> OpenVPN (private/ownvpn/F6-OVPN-72E.ru.md).
  'fns'    PURE function calls {fn, args} of the Python reference; tests/ov_driver_f6.lua replays them on the Lua twin:
           ov_ovprof.parse_profile / merge / login_text (GL NordVPN profiles: 4 remotes on ports 1231-1234, verify-x509-name,
           the login from the GL auth file or an inline block), ov_ovpn.argv (verify-x509-name), ov_import path helpers and import_gl of
           a STAND-LIKE GL configuration (pair 5841 WG + 4192 OpenVPN, lane 676 WG + 9231 OpenVPN with the same target list,
           lane 8065 OpenVPN), ov_dns.servers_text with the live OpenVPN pair device.
  'models' + 'ctl'  controller sequences (the format of ov_cases_w.json: tests/ov_driver_w.lua replays them) on the stand model:
           the GOLDEN RULE walk - every WG server of the failed carrier once (account check / storm guard never hold it), only
           then the OpenVPN member; the reverse (the OpenVPN executor has no host left -> WG); the return per the user setting;
           a lane with two protocols.
Run: python router/ownvpn/tests/gen_ov_cases_f6.py   (rewrites ov_cases_f6.json; review the diff)."""
import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
sys.path.insert(0, str(HERE))
import gen_ov_cases as G  # noqa: E402
import gen_ov_cases_w as W  # noqa: E402
import ov_ctl  # noqa: E402
import ov_dns  # noqa: E402
import ov_import  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovprof  # noqa: E402

show, peer, PRIV = G.show, G.peer, G.PRIV_A
CA = ['-----BEGIN CERTIFICATE-----', 'MIIFCjCCAvKgAwIBAgIBATANBgkqhkiG9w0BAQ0FADA5MQswCQYDVQQGEwJQQTEQ', '-----END CERTIFICATE-----']
KEY = ['-----BEGIN OpenVPN Static key V1-----', 'e685bdaf659a25a200e2b9e39e51ff03', '-----END OpenVPN Static key V1-----']
KEY2 = ['-----BEGIN OpenVPN Static key V1-----', '0000000000000000000000000000ffff', '-----END OpenVPN Static key V1-----']
AUTH = '/etc/openvpn/profiles/40354/auth/username_password.txt'
AUTH_TEXT = 'example-user\nfake-pass-word\n'  # fictitious (secret scanner allowlist: example / fake)


def blk(name, body):
    return ['<' + name + '>'] + body + ['</' + name + '>']


def nord(host, ip, key=KEY, auth=AUTH, extra=()):
    """A GL / NordVPN profile as the stand keeps it (/etc/openvpn/profiles/40354/<host>.udp.ovpn): one host, ports 1231-1234."""
    lines = ['client', 'dev tun', 'proto udp'] + ['remote %s %d' % (ip, p) for p in (1231, 1232, 1233, 1234)] + [
        'resolv-retry infinite', 'remote-random', 'nobind', 'tun-mtu 1500', 'tun-mtu-extra 32', 'mssfix 1450', 'persist-key',
        'persist-tun', 'ping 15', 'ping-restart 0', 'ping-timer-rem', 'reneg-sec 0', 'comp-lzo no',
        'verify-x509-name CN=%s' % host, 'remote-cert-tls server', 'auth-user-pass' + (' ' + auth if auth else ''), 'verb 3',
        'pull', 'fast-io', 'cipher AES-256-CBC', 'auth SHA512'] + list(extra) + blk('ca', CA) + ['key-direction 1'] + blk(
        'tls-auth', key)
    return '\n'.join(lines) + '\n'


# ---- the stand configuration (route_policy of private/fix-a1270/gl-reference/route_policy.before-ovpn-test.txt) -----------------
DE_OV = [('40354_2063', 'de1063.nordvpn.com', '203.0.113.63'), ('40354_2043', 'de1043.nordvpn.com', '203.0.113.43'),
         ('40354_2065', 'de1065.nordvpn.com', '203.0.113.65'), ('40354_2058', 'de1058.nordvpn.com', '203.0.113.58'),
         ('40354_2061', 'de1061.nordvpn.com', '203.0.113.61')]
UA_OV = [('40354_2035', 'ua35.nordvpn.com', '198.51.100.35'), ('40354_2047', 'ro47.nordvpn.com', '198.51.100.47')]
ES_OV = [('40354_2053', 'es53.nordvpn.com', '192.0.2.53'), ('40354_2054', 'es54.nordvpn.com', '192.0.2.54')]
ALL_OV = DE_OV + UA_OV + ES_OV
PATH = '/etc/openvpn/profiles/40354/%s.udp.ovpn'

NETWORK = show('network', [
    ('lan', 'interface', [('proto', 'static'), ('device', 'br-lan')]),
    ('wgclient1', 'interface', [('proto', 'wgclient'), ('config', 'peer_2057')]),
    ('wgclient2', 'interface', [('proto', 'wgclient'), ('config', 'peer_2079')]),
    ('ovpnclient1', 'interface', [('proto', 'ovpnclient'), ('config', '40354_2053')]),
    ('ovpnclient2', 'interface', [('proto', 'ovpnclient'), ('config', '40354_2035')]),
    ('ovpnclient3', 'interface', [('proto', 'ovpnclient'), ('config', '40354_2063')]),
])
DE_WG = [('peer_2079', 'de1079.nordvpn.com', '203.0.113.79'), ('peer_2077', 'de1077.nordvpn.com', '203.0.113.77'),
         ('peer_2081', 'de1081.nordvpn.com', '203.0.113.81'), ('peer_2084', 'de1084.nordvpn.com', '203.0.113.84'),
         ('peer_2064', 'de1064.nordvpn.com', '203.0.113.164'), ('peer_2074', 'de1074.nordvpn.com', '203.0.113.74')]
UA_WG = [('peer_2057', 'ua57.nordvpn.com', '198.51.100.57'), ('peer_2048', 'ua48.nordvpn.com', '198.51.100.48'),
         ('peer_2049', 'ua49.nordvpn.com', '198.51.100.49')]
WIREGUARD = show('wireguard', [('group_10004', 'groups', [('group_name', 'NordVPN')])] + [
    peer(sec, '10004', name, ip + ':51820', 'pub' + sec.split('_')[1], PRIV) for sec, name, ip in DE_WG + UA_WG])
OVPNCLIENT = show('ovpnclient', [('group_40354', 'groups', [('group_id', '40354'), ('group_name', 'NordVPN')])] + [
    (sec, 'clients', [('group_id', '40354'), ('client_id', sec.split('_')[1]), ('name', host + '.udp'),
                      ('path', PATH % host), ('remote', [ip + ':%d' % p for p in (1231, 1232, 1233, 1234)])])
    for sec, host, ip in ALL_OV])
RP = show('route_policy', [
    ('global', 'policy', [('enabled', '1')]),
    ('anon_rule_0', 'rule', [('name', 'WireGuard Украина'), ('tunnel_id', '676'), ('killswitch', '1'), ('via_type', 'wireguard'),
                             ('group_id', '10004'), ('profiles', '/etc/vpn_profiles.d/profile676'), ('to_type', 'ipset'),
                             ('to_manual', '1'), ('to', 'dst_net676'), ('to_list_external', '/etc/domain_mac_list/dst_net676'),
                             ('via', 'wgclient1'), ('mark', '0x1000'), ('enabled', '1'), ('peer_id', '2057')]),
    ('anon_rule_1', 'rule', [('name', 'OpenVPN Украина + Румыния'), ('tunnel_id', '9231'), ('killswitch', '1'),
                             ('via_type', 'openvpn'), ('group_id', '40354'), ('client_id', '2035'),
                             ('profiles', '/etc/vpn_profiles.d/profile9231'), ('to_type', 'ipset'), ('to_manual', '1'),
                             ('to', 'dst_net9231'), ('to_list_external', '/etc/domain_mac_list/dst_net9231'),
                             ('via', 'ovpnclient2'), ('mark', '0xb000'), ('enabled', '1')]),
    ('anon_rule_2', 'rule', [('name', 'OpenVPN Банк Испания'), ('tunnel_id', '8065'), ('killswitch', '1'),
                             ('via_type', 'openvpn'), ('group_id', '40354'), ('profiles', '/etc/vpn_profiles.d/profile8065'),
                             ('to_type', 'ipset'), ('to_manual', '1'), ('to', 'dst_net8065'),
                             ('to_list_external', '/etc/domain_mac_list/dst_net8065'), ('via', 'ovpnclient1'),
                             ('mark', '0xa000'), ('enabled', '1'), ('client_id', '2053')]),
    ('anon_rule_3', 'rule', [('name', 'WireGuard Герм'), ('tunnel_id', '5841'), ('enabled', '1'), ('killswitch', '1'),
                             ('via_type', 'wireguard'), ('group_id', '10004'), ('profiles', '/etc/vpn_profiles.d/profile5841'),
                             ('via', 'wgclient2'), ('mark', '0x2000'), ('peer_id', '2079')]),
    ('anon_rule_4', 'rule', [('name', 'OpenVPN Герм'), ('tunnel_id', '4192'), ('killswitch', '1'), ('via_type', 'openvpn'),
                             ('group_id', '40354'), ('profiles', '/etc/vpn_profiles.d/profile4192'), ('via', 'ovpnclient3'),
                             ('enabled', '1'), ('mark', '0xc000'), ('client_id', '2063')]),
])
LISTS = {'anon_rule_4': '\n'.join(x[0] for x in DE_OV) + '\n', 'anon_rule_1': '40354_2035\n40354_2047\n',
         'anon_rule_2': '40354_2053\n40354_2054\n'}
PROFILES = {sec: nord(host, ip) for sec, host, ip in ALL_OV}
PROFILES['40354_2065'] = nord('de1065.nordvpn.com', '203.0.113.65', key=KEY2)  # another tls key: skipped (VPN-OWN-160)
PROFILES.pop('40354_2058')                                                       # unreadable: named (unread)
LANE_TEXT = '# Украина\nrozetka.com.ua\nprivatbank.ua\n'
LANE_LISTS = {'/etc/domain_mac_list/dst_net676': LANE_TEXT,
              '/etc/domain_mac_list/dst_net9231': 'privatbank.ua\n\nrozetka.com.ua\n',  # the same targets, other order
              '/etc/domain_mac_list/dst_net8065': 'caixabank.es\n'}
UCI = {'network': NETWORK, 'wireguard': WIREGUARD, 'ovpnclient': OVPNCLIENT, 'route_policy': RP}
STAND = dict(UCI, ovpn_lists=LISTS, ovpn_profiles=PROFILES, ovpn_auth={AUTH: AUTH_TEXT}, lane_lists=LANE_LISTS)

FNS = []


def fn(name, *args):
    FNS.append({'fn': name, 'args': list(args)})


# ---- profiles -----------------------------------------------------------------------------------------------------------
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63'))
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', auth=None, extra=['verify-x509-name de1063 name-prefix']))
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', auth='/etc/shadow'))                    # a foreign file: refused
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', auth='/etc/openvpn/../shadow'))          # .. : refused
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', extra=['verify-x509-name CN=x;reboot']))  # one argv item: harmless
fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', extra=['verify-x509-name CN=x bogus']))   # unknown type
# Nano p2 X1: a quoted subject with spaces is accepted (one argv item); a quote / backslash / leading '-' inside is refused
X509_MORE = ['verify-x509-name "CN=Example Inc,O=Org" subject', 'verify-x509-name "C=DE, CN=de1063.nordvpn.com"',
             "verify-x509-name \"CN=it's\"", 'verify-x509-name "CN=a\\b"', 'verify-x509-name -CN', 'verify-x509-name "CN=open',
             'verify-x509-name "CN=x" subject extra']
fn('prof.parse', '\n'.join(nord('es53.nordvpn.com', '192.0.2.53', auth=None).split('\n')[:-1] + blk(
    'auth-user-pass', ['example-user', 'fake-pass-word'])) + '\n')                                    # inline login
for line in X509_MORE:
    fn('prof.parse', nord('de1063.nordvpn.com', '203.0.113.63', extra=[line]))
fn('ovpn.argv', dict(SPEC_X := {'dev': 'ovo3', 'host': '203.0.113.63', 'port': 1231, 'proto': 'udp',
                                'ca': '/var/run/homensai-ov/ovpn/ovo3/ca.pem'}, x509='CN=Example Inc,O=Org', x509_type='subject'),
   '/var/run/homensai-ov/ovpn/ovo3')
for case in ('two', 'mixed', 'one-bad', 'none', 'unread-first'):
    items = {'two': [{'sec': 'a', 'text': PROFILES['40354_2063']}, {'sec': 'b', 'text': PROFILES['40354_2043']}],
             'mixed': [{'sec': 'a', 'text': PROFILES['40354_2063']}, {'sec': 'b', 'text': PROFILES['40354_2065']}],
             'one-bad': [{'sec': 'a', 'text': 'client\n'}, {'sec': 'b', 'text': PROFILES['40354_2043']}],
             'none': [{'sec': 'a', 'text': 'x'}],
             'unread-first': [{'sec': 'a', 'text': None}, {'sec': 'b', 'text': PROFILES['40354_2061']}]}[case]
    fn('prof.merge', items)
fn('prof.merge', [{'sec': 's%d' % i, 'text': nord('h%d' % i, '203.0.113.%d' % (100 + i))} for i in range(20)])  # MAX_SERVERS
for t in (AUTH_TEXT, 'u\r\np\r\n', 'only-one-line\n', '\nfake\n', 'u\np', None, 'x' * 2000):
    fn('prof.login_text', t)
# ---- the process argv (the certificate name of the chosen server) --------------------------------------------------------
SPEC = {'dev': 'ovo3', 'host': '203.0.113.63', 'port': 1231, 'proto': 'udp', 'ca': '/var/run/homensai-ov/ovpn/ovo3/ca.pem',
        'tls_auth': '/var/run/homensai-ov/ovpn/ovo3/tls.key', 'key_direction': 1, 'cipher': 'AES-256-CBC', 'auth': 'SHA512',
        'comp_lzo': 'no', 'x509': 'CN=de1063.nordvpn.com'}
fn('ovpn.argv', SPEC, '/var/run/homensai-ov/ovpn/ovo3')
fn('ovpn.argv', dict(SPEC, x509_type='name'), '/var/run/homensai-ov/ovpn/ovo3')
fn('ovpn.argv', dict(SPEC, x509="CN=a'b"), '/var/run/homensai-ov/ovpn/ovo3')  # a quote never reaches the Lua executor's sh
fn('ovpn.argv', dict(SPEC, x509_type='name', x509=None), '/var/run/homensai-ov/ovpn/ovo3')
# ---- the import of the stand configuration -------------------------------------------------------------------------------
fn('import.list_paths', UCI)
fn('import.profile_paths', UCI, LISTS)
fn('import.profile_paths', UCI, None)
fn('import.auth_paths', PROFILES)
fn('import.lane_paths', UCI)
fn('import.list_secs', '40354_2063\n 40354_2043 \nbad line\n../x\n40354_2063\n')
for p, k in (('/etc/vpn_profiles.d/profile4192', 'list'), ('/etc/vpn_profiles.d/../shadow', 'list'), (AUTH, 'ovpn'),
             ('/etc/openvpn/../shadow', 'ovpn'), ('/etc/shadow', 'ovpn'), ('/etc/domain_mac_list/dst_net676', 'lane'),
             ('/tmp/x', 'lane'), ('/etc/openvpn/a', 'nope'), (None, 'ovpn')):
    fn('import.read_ok', p, k)  # Nano p3 D3: the last check right before cmd_import reads a GL file
fn('import.gl', STAND)
fn('import.gl', dict(STAND, ovpn_auth={}))                                      # no auth file read -> the uci login
fn('import.gl', dict(STAND, ovpn_auth={}, ovpnclient=OVPNCLIENT + "ovpnclient.group_40354.username='example-group'\n"
                     + "ovpnclient.group_40354.password='fake-group-word'\n"))  # the group login
fn('import.gl', dict(STAND, lane_lists={}))                                     # lists unread: two lanes, never merged
fn('import.gl', dict(STAND, ovpn_lists={}))                                     # no GL server list: one profile per tunnel
fn('import.gl', UCI)                                                            # nothing read: VPN-OWN-009 as before
MODEL = ov_import.import_gl(STAND)[0]
fn('dns.servers_text', MODEL, ['9.9.9.9'], None, None, {'v3': 'ovo3', 'v1': 'ovo1'})
fn('dns.servers_text', MODEL, ['9.9.9.9'], None, None, {'v3': 'ovo53'})
fn('dns.servers_text', MODEL, ['9.9.9.9'], None, None, None)

# ---- the controller: scenario (б) on the stand model ---------------------------------------------------------------------
# t2 = WG «Герм» (pair carrier, six servers), v3 = OpenVPN «Герм» (pair reserve), t1 + v1 = lane «Украина», v2 = lane «Испания»
ON_OV = ov_model.switch_member(MODEL, 'c1', 'v3')[0]
MODELS = {'stand': MODEL, 'stand-on-ovpn': ON_OV}
F, T = False, True
LANES_OK = {'t1': T, 'v1': T, 'v2': T}
LCFG = {'dst_net676': {'character': 'normal', 'other_country': False, 'return_after': 0, 'other_protocol': True},
        'dst_net8065': {'character': 'normal', 'other_country': False, 'return_after': 0, 'other_protocol': False}}
STAND_CFG = {'jitter': 0, 'warm': 'off', 'return_primary': 'always', 'return_after': 120}  # check_after 3 = the default


def tick(probes, now, ok=None, facts=None):
    return {'probes': dict(LANES_OK, **probes), 'now': now, 'wan': True, 'ok': ok, 'facts': facts or {'sessions': 2},
            'pre': [], 'pick': False}


WG_DEAD = {'t2': F, 'v3': T}
SEQS = [
    # the -72d bug: three silent WG servers opened the account check, it held the walk (VPN-OWN-095) or moved the pair at once;
    # now every WG server of the carrier is tried once, the account check never holds the walk, and only then OpenVPN
    {'name': 'b-all-wg-dead-walk-then-ovpn', 'model': 'stand', 'cfg': STAND_CFG, 'lcfg': LCFG,
     'ticks': [tick(WG_DEAD, 1), tick(WG_DEAD, 2, ok=F), tick(WG_DEAD, 14, ok=F), tick(WG_DEAD, 26, ok=F),
               tick(WG_DEAD, 38, ok=F), tick(WG_DEAD, 50, ok=F), tick(WG_DEAD, 62, ok=T),
               # WG answers again: the return to the primary per the user setting (healthy_primary 120 s)
               tick({'t2': T, 'v3': T}, 70), tick({'t2': T, 'v3': T}, 150), tick({'t2': T, 'v3': T}, 191, ok=T),
               tick({'t2': T, 'v3': T}, 200)]},
    # the same with the setting «hold the working channel» (never): the pair stays on OpenVPN
    {'name': 'b-hold-reserve-no-return', 'model': 'stand', 'cfg': dict(STAND_CFG, return_primary='never'), 'lcfg': LCFG,
     'ticks': [tick(WG_DEAD, 1), tick(WG_DEAD, 2, ok=F), tick(WG_DEAD, 14, ok=F), tick(WG_DEAD, 26, ok=F),
               tick(WG_DEAD, 38, ok=F), tick(WG_DEAD, 50, ok=F), tick(WG_DEAD, 62, ok=T), tick({'t2': T, 'v3': T}, 400)]},
    # the storm guard (attempts per minute) never holds the walk either
    {'name': 'b-storm-guard-never-holds-the-walk', 'model': 'stand', 'cfg': dict(STAND_CFG, attempts_per_min=2), 'lcfg': LCFG,
     'ticks': [tick(WG_DEAD, 1), tick(WG_DEAD, 2, ok=F), tick(WG_DEAD, 3, ok=F), tick(WG_DEAD, 4, ok=F),
               tick(WG_DEAD, 5, ok=F)]},
    # nothing answers: the walk ends (159), a new round starts after the blocks; the kill switch holds (055), never GL
    {'name': 'b-everything-dead-new-round', 'model': 'stand', 'cfg': dict(STAND_CFG, block_steps=[60]), 'lcfg': LCFG,
     'ticks': [tick({'t2': F, 'v3': F}, 1), tick({'t2': F, 'v3': F}, 2, ok=F), tick({'t2': F, 'v3': F}, 14, ok=F),
               tick({'t2': F, 'v3': F}, 26, ok=F), tick({'t2': F, 'v3': F}, 38, ok=F), tick({'t2': F, 'v3': F}, 50, ok=F),
               tick({'t2': F, 'v3': F}, 62, ok=F), tick({'t2': F, 'v3': F}, 70), tick({'t2': F, 'v3': F}, 125)]},
    # the reverse: the OpenVPN carrier is dead - its executor walks its hosts first (ovpn_next True), WG only when none is left
    {'name': 'b-ovpn-dead-walk-then-wg', 'model': 'stand-on-ovpn', 'cfg': STAND_CFG, 'lcfg': LCFG,
     'ticks': [tick({'t2': T, 'v3': F}, 1, facts={'sessions': 2, 'ovpn_next': {'v3': T}}),
               tick({'t2': T, 'v3': F}, 2, ok=F, facts={'sessions': 2, 'ovpn_next': {'v3': T}}),
               tick({'t2': T, 'v3': F}, 20, ok=F, facts={'sessions': 2, 'ovpn_next': {'v3': T}}),
               tick({'t2': T, 'v3': F}, 40, ok=F, facts={'sessions': 2, 'ovpn_next': {'v3': T}}),
               tick({'t2': T, 'v3': F}, 60, ok=T, facts={'sessions': 2, 'ovpn_next': {'v3': F}})]},
    # lane «Украина» (WG 676 + OpenVPN 9231, setting other protocol on): every WG server of the lane first, then OpenVPN
    {'name': 'lane-two-protocols-walk-then-ovpn', 'model': 'stand', 'cfg': STAND_CFG, 'lcfg': LCFG,
     'ticks': [tick({'t2': T, 'v3': T, 't1': F}, 1), tick({'t2': T, 'v3': T, 't1': F}, 2, ok=F),
               tick({'t2': T, 'v3': T, 't1': F}, 14, ok=F), tick({'t2': T, 'v3': T, 't1': F}, 26, ok=F),
               tick({'t2': T, 'v3': T, 't1': F}, 38, ok=T)]},
    # lane «Испания» (OpenVPN only): its executor walks its hosts; no host left = the lane is down (073), never the pair
    {'name': 'lane-ovpn-only-down', 'model': 'stand', 'cfg': STAND_CFG, 'lcfg': LCFG,
     'ticks': [tick({'t2': T, 'v3': T, 'v2': F}, 1, facts={'sessions': 2, 'ovpn_next': {'v2': T}}),
               tick({'t2': T, 'v3': T, 'v2': F}, 2, ok=F, facts={'sessions': 2, 'ovpn_next': {'v2': T}}),
               tick({'t2': T, 'v3': T, 'v2': F}, 30, facts={'sessions': 2, 'ovpn_next': {'v2': F}})]},
]


def run(s):
    """The sequence runner of gen_ov_cases_w (the same replay as ov_driver_w.lua) on THIS file's models."""
    model = MODELS[s['model']]
    st, out = {}, []
    for t in s['ticks']:
        now = t['now']
        act, st = ov_ctl.decide(model, st, t['probes'], now, s['cfg'], t['wan'], t['facts'])
        lane = None
        if act['do'] == 'none':
            lane, st = ov_ctl.decide_lanes(model, st, t['probes'], now, s['cfg'], s['lcfg'], t['wan'], t['facts'])
            act2 = lane
        else:
            act2 = act
        model, st = W.apply(model, st, act2, t['ok'], now, s['cfg'])
        st = ov_ctl.prune(st, now, s['cfg'])
        out.append({'act': act, 'lane': lane, 'st': st})
    return out


def call(f, args):
    if f == 'prof.parse':
        return list(ov_ovprof.parse_profile(*args))
    if f == 'prof.merge':
        return list(ov_ovprof.merge(*args))
    if f == 'prof.login_text':
        return list(ov_ovprof.login_text(*args))
    if f == 'ovpn.argv':
        return list(ov_ovpn.argv(*args))
    if f == 'import.list_paths':
        return ov_import.ovpn_list_paths(*args)
    if f == 'import.profile_paths':
        return ov_import.ovpn_profile_paths(*args)
    if f == 'import.auth_paths':
        return ov_import.ovpn_auth_paths(*args)
    if f == 'import.lane_paths':
        return ov_import.lane_list_paths(*args)
    if f == 'import.list_secs':
        return ov_import.list_secs(*args)
    if f == 'import.read_ok':
        return ov_import.read_ok(*args)
    if f == 'import.gl':
        return list(ov_import.import_gl(*args))
    if f == 'dns.servers_text':
        return ov_dns.servers_text(*args)
    raise KeyError(f)


def build():
    return {'_about': 'Shared cases of a12-72e F6 (OpenVPN on the real GL data, scenario b WG <-> OpenVPN). Generated by '
                      'gen_ov_cases_f6.py - do not edit by hand.',
            'fns': [dict(c, out=call(c['fn'], copy.deepcopy(c['args']))) for c in FNS],
            'models': MODELS, 'ctl': [dict(s, out=run(s)) for s in SEQS]}


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_f6.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                           encoding='utf-8', newline='\n')
    print('ov_cases_f6.json: %d functions, %d sequences' % (len(data['fns']), len(data['ctl'])))
