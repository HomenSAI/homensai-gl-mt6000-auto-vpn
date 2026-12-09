# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases_g2.json: the shared cases of stage G part 2 (phase F6): the .ovpn profile import
(ov_ovprof.parse_profile / describe / secrets_of / spec), the GL import hook (ov_import with ovpn_profiles), the server
order host -> port -> protocol, pick() with the AUTH policy, the routes / kill switch / probe tables, the liveness verdict
and the make-before-break plan. The Python module is the reference; ov_driver_g2.lua replays it on the Lua twin.
Fictitious hosts (RFC 5737), fictitious PEM bodies and credentials only.
Run: python router/ownvpn/tests/gen_ov_cases_g2.py   (rewrites ov_cases_g2.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
import ov_import as I  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402

CA = ['-----BEGIN CERTIFICATE-----', 'FAKECAFAKECA', '-----END CERTIFICATE-----']
KEY = ['-----BEGIN OpenVPN Static key V1-----', '00fake00', '-----END OpenVPN Static key V1-----']


def blk(name, body):
    return ['<' + name + '>'] + body + ['</' + name + '>']


def prof(*lines, ca=True, ta=True):
    out = list(lines)
    if ca:
        out += blk('ca', CA)
    if ta:
        out += blk('tls-' + 'auth', KEY)
    return '\n'.join(out) + '\n'


NORD = ['client', 'dev tun', 'proto udp', 'remote 203.0.113.10 1194', 'resolv-retry infinite', 'remote-random',
        'nobind', 'tun-mtu 1500', 'mssfix 1450', 'persist-key', 'persist-tun', 'ping 15', 'ping-restart 0',
        'reneg-sec 0', 'comp-lzo no', 'verify-x509-name CN=de1.example', 'remote-cert-tls server',
        'auth-user-pass', 'verb 3', 'pull', 'fast-io', 'cipher AES-256-CBC', 'auth SHA512', 'key-direction 1',
        'up /etc/evil.sh', 'script-security 2']
PROFILES = [
    {'name': 'nord-udp', 'text': prof(*NORD)},
    {'name': 'nord-crlf', 'text': prof(*NORD).replace('\n', '\r\n')},
    {'name': 'multi-remote', 'text': prof('client', 'dev tun', 'proto udp', 'port 1194', 'remote 203.0.113.10',
                                          'remote 203.0.113.11 443 tcp', 'remote de2.example.net 1194',
                                          'remote 203.0.113.10 1194', 'remote 203.0.113.12 1195 udp',
                                          'auth-user-pass', 'comp-lzo')},
    {'name': 'tls-crypt-gcm', 'text': '\n'.join(['client', 'dev tun', 'proto tcp-client', 'remote 198.51.100.7 443',
                                                  'auth-user-pass', 'cipher aes-256-gcm'] + blk('ca', CA)
                                                 + blk('tls-' + 'crypt', KEY)) + '\n'},
    {'name': 'tls-auth-dir-inline', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass',
                                                 'tls-auth [inline] 0')},
    {'name': 'no-tls-key', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', ta=False)},
    {'name': 'only-names', 'text': prof('client', 'remote de1.example.net 1194', 'auth-user-pass')},
    {'name': 'ca-file', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', 'ca /etc/ca.crt', ca=False)},
    {'name': 'no-ca', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', ca=False)},
    {'name': 'client-cert', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass') + '<cert>\nX\n</cert>\n'},
    {'name': 'compress', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', 'compress lz4')},
    {'name': 'tap', 'text': prof('client', 'dev tap', 'remote 203.0.113.10', 'auth-user-pass')},
    {'name': 'bf-cipher', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', 'cipher BF-CBC')},
    {'name': 'auth-file', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass /etc/pw.txt')},
    {'name': 'no-auth-user-pass', 'text': prof('client', 'remote 203.0.113.10')},
    {'name': 'remote-bad-port', 'text': prof('client', 'remote 203.0.113.10 70000', 'auth-user-pass')},
    {'name': 'unclosed-block', 'text': 'client\nremote 203.0.113.10\nauth-user-pass\n<ca>\n' + CA[0] + '\n'},
    {'name': 'tls-both', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass') + '\n'.join(
        blk('tls-' + 'crypt', KEY)) + '\n'},
    {'name': 'bad-key-body', 'text': '\n'.join(['client', 'remote 203.0.113.10', 'auth-user-pass'] + blk('ca', CA)
                                               + blk('tls-' + 'auth', ['nonsense'])) + '\n'},
    {'name': 'mtu-low', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass', 'tun-mtu 900')},
    {'name': 'empty', 'text': ''},
    {'name': 'not-text', 'text': 42},
    {'name': 'too-big', 'text': prof('client', 'remote 203.0.113.10', 'auth-user-pass') + '#' * 70000},
]
USER, PASS = 'example-user', 'fake-pa"ss\\word'
ENTRY = P.describe(P.parse_profile(PROFILES[2]['text'])[0], 'v1', 'ovo1')
ENTRY_TA = P.describe(P.parse_profile(PROFILES[0]['text'])[0], 'v2', 'ovo2', 'ovpnclient1', 'ovpnclient:40354_2034',
                      'pair')
RUN = '/var/run/homensai-ov'

ORDERS = [{'name': 'from-0', 'cur': 0}, {'name': 'from-1-tcp', 'cur': 1}, {'name': 'from-3', 'cur': 3},
          {'name': 'cur-bad', 'cur': 9}, {'name': 'cur-none', 'cur': None}]
FOUR = {'servers': [{'host': '203.0.113.10', 'port': 1194, 'proto': 'udp'},
                    {'host': '203.0.113.10', 'port': 443, 'proto': 'tcp'},
                    {'host': '203.0.113.10', 'port': 1195, 'proto': 'udp'},
                    {'host': '203.0.113.11', 'port': 443, 'proto': 'udp'},
                    {'host': '203.0.113.12', 'port': 1194, 'proto': 'udp'}]}
PICKS = [
    {'name': 'free', 'cur': 0, 'st': {}, 'now': 1000},
    {'name': 'next-host-paused', 'cur': 0, 'st': {'paused': {'203.0.113.12': 1100}}, 'now': 1000},
    # lesson 11: an exclusion left by the old policy is forgiven (a refusal is the account's rate limit)
    {'name': 'old-exclusion-forgiven', 'cur': 0,
     'st': {'paused': {'203.0.113.12': 1100}, 'excluded': ['203.0.113.11']}, 'now': 1000},
    {'name': 'account-stops-all', 'cur': 0, 'st': {'account': {'n': 1, 'until': 1200}}, 'now': 1000},
    {'name': 'storm', 'cur': 0, 'st': {'att': [995, 996, 997, 998, 999, 1000]}, 'now': 1000},
    {'name': 'all-hosts-out', 'cur': 0,
     'st': {'account': {'n': 1, 'until': 1300, 'last': 1000, 'hosts': ['203.0.113.10']}}, 'now': 1000},
    # a12-73 (ov_stops, the golden rule): the account / storm guards hold only TRIED hosts - every host tried (a soft record or a
    # refused login) and the guard full = no candidate; an untried host passes them (the cases above)
    {'name': 'storm-all-tried', 'cur': 0, 'st': {'att': [995, 996, 997, 998, 999, 1000],
                                                  'soft': {'203.0.113.10': [1, 100], '203.0.113.11': [1, 100],
                                                           '203.0.113.12': [1, 100]}}, 'now': 1000},
    {'name': 'account-all-tried', 'cur': 0,
     'st': {'account': {'n': 3, 'until': 1300, 'last': 1000, 'hosts': ['203.0.113.10', '203.0.113.11', '203.0.113.12']}},
     'now': 1000},
]
LIVE = [[0, {'alive': False}, True], [2, {'alive': True}, False], [0, {'code': O.C('OWN-OVPN-TX-NO-RX')}, False],
        [0, {}, False], [2, {}, False], [1, {}, None], [None, None, None], [-1, {}, False]]
GL_NET = '\n'.join(["network.ovpnclient1=interface", "network.ovpnclient1.proto='ovpnclient'",
                    "network.ovpnclient1.config='40354_2034'"]) + '\n'
GL_RP = '\n'.join(["route_policy.r1=rule", "route_policy.r1.enabled='1'", "route_policy.r1.via='ovpnclient1'"]) + '\n'
GL_OC = '\n'.join(["ovpnclient.40354_2034=clients", "ovpnclient.40354_2034.username='%s'" % USER,
                   "ovpnclient.40354_2034.password='%s'" % 'fake-gl-word']) + '\n'
GL_OC_NOPW = "ovpnclient.40354_2034=clients\n"
IMPORTS = [
    {'name': 'gl-ovpn-imported', 'texts': {'network': GL_NET, 'route_policy': GL_RP, 'ovpnclient': GL_OC,
                                           'ovpn_profiles': {'40354_2034': PROFILES[0]['text']}}},
    {'name': 'gl-ovpn-no-profile', 'texts': {'network': GL_NET, 'route_policy': GL_RP, 'ovpnclient': GL_OC}},
    {'name': 'gl-ovpn-no-login', 'texts': {'network': GL_NET, 'route_policy': GL_RP, 'ovpnclient': GL_OC_NOPW,
                                           'ovpn_profiles': {'40354_2034': PROFILES[0]['text']}}},
    {'name': 'gl-ovpn-bad-profile', 'texts': {'network': GL_NET, 'route_policy': GL_RP, 'ovpnclient': GL_OC,
                                              'ovpn_profiles': {'40354_2034': PROFILES[11]['text']}}},
]
SWITCH = [
    {'name': 'first-start', 'entry': 'ta', 'old': None, 'idx': 0, 'new': 'ovo2', 'table': 5201},
    {'name': 'mbb-to-host-2', 'entry': 'multi', 'old': 'ovo1', 'idx': 2, 'new': 'ovo3', 'table': 5201},
    {'name': 'same-dev-refused', 'entry': 'multi', 'old': 'ovo1', 'idx': 1, 'new': 'ovo1', 'table': 5201},
    {'name': 'bad-idx', 'entry': 'multi', 'old': 'ovo1', 'idx': 7, 'new': 'ovo2', 'table': 5201},
    {'name': 'bad-dev', 'entry': 'multi', 'old': 'ovo1', 'idx': 1, 'new': 'tun0', 'table': 5201},
    {'name': 'bad-table', 'entry': 'multi', 'old': 'ovo1', 'idx': 1, 'new': 'ovo2', 'table': 0},
]
ENTRIES = {'ta': ENTRY_TA, 'multi': ENTRY}


def three(r):
    return list(r)


def build():
    return {
        'profiles': [{'name': p['name'], 'text': p['text'], 'out': three(P.parse_profile(p['text']))}
                     for p in PROFILES],
        'entry': ENTRY, 'entry_ta': ENTRY_TA,
        'secrets': [list(P.secrets_of('v2', {'ca': 'x', 'tls': None}, USER, PASS)),
                    list(P.secrets_of('v2', {'ca': 'x'}, USER, 'bad\nword')),
                    list(P.secrets_of('v2', {}, USER, PASS))],
        'files': [P.files(ENTRY_TA, RUN + '/ovo2/'), P.files(ENTRY, RUN + '/ovo1')],
        'spec': [P.spec(ENTRY_TA, 0, 'ovo2', RUN + '/ovo2'), P.spec(ENTRY, 1, 'ovo3', RUN + '/ovo3', 65536),
                 P.spec(ENTRY, 9, 'ovo3', RUN), P.spec(ENTRY, True, 'ovo3', RUN)],
        'argv_of_spec': list(O.argv(P.spec(ENTRY_TA, 0, 'ovo2', RUN + '/ovo2'), RUN + '/ovo2')),
        'order': [{'name': o['name'], 'cur': o['cur'], 'out': P.order(FOUR, o['cur'])} for o in ORDERS],
        'four': FOUR,
        'pick': [{'name': p['name'], 'cur': p['cur'], 'st': p['st'], 'now': p['now'],
                  'out': list(P.pick(FOUR, p['cur'], p['st'], p['now']))} for p in PICKS],
        'free_dev': [P.free_dev(u) for u in ([], ['ovo1'], ['ovo1', 'ovo2', 'ovo4'], None)],
        'route': [P.route_steps('ovo2', 5201), P.route_steps('ovw1', 5201), P.route_steps('ovo2', 0)],
        'kill': [P.killswitch_steps(5201, 'ovo2'), P.killswitch_steps(5201, None)],
        'probe': [P.probe_steps('ovo3'), P.probe_steps('ovo100')],
        'live': [{'input': x, 'out': list(P.live(*x))} for x in LIVE],
        'imports': [{'name': c['name'], 'texts': c['texts'], 'out': list(I.import_gl(c['texts']))} for c in IMPORTS],
        'switch': [{'name': s['name'], 'entry': s['entry'], 'old': s['old'], 'idx': s['idx'], 'new': s['new'],
                    'table': s['table'], 'out': P.switch_plan(ENTRIES[s['entry']], s['old'], s['idx'], s['new'],
                                                              s['table'], RUN)} for s in SWITCH],
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases_g2.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                           encoding='utf-8', newline='\n')
    print('ov_cases_g2.json: %d profiles, %d picks, %d imports, %d switch plans' % (
        len(data['profiles']), len(data['pick']), len(data['imports']), len(data['switch'])))
