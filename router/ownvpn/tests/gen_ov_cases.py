# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Generates router/ownvpn/tests/ov_cases.json: the shared cases of the own VPN module core. The Python modules (py/) are
the reference; tests/ov_driver.lua replays every input on the Lua twin and test_ov_core.py compares the answers.

Fictitious data only: every key spells FAKE/TEST (fake_key), hosts are example names or documentation addresses.
Run: python router/ownvpn/tests/gen_ov_cases.py   (rewrites ov_cases.json; review the diff)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / '../files/usr/lib/homensai-ov/py'))
import ov_import  # noqa: E402
import ov_journal  # noqa: E402
import ov_model  # noqa: E402
import ov_plan  # noqa: E402
import ov_uci  # noqa: E402


def fake_key(tag):
    """A syntactically valid WireGuard key that is obviously fictitious (secret scanner allowlist: 'fake'/'test')."""
    body = (tag + 'FAKEtest' * 8)[:42]
    return body + 'A='


PRIV_A, PRIV_B, PRIV_C = fake_key('privA'), fake_key('privB'), fake_key('privC')
PSK_B = fake_key('pskB')


def show(config, sections):
    """[(name, type, [(option, value | [values])])] -> `uci show` text with uci's own quoting."""
    out = []
    for name, typ, opts in sections:
        out.append("%s.%s=%s" % (config, name, typ))
        for k, v in opts:
            vals = v if isinstance(v, list) else [v]
            out.append("%s.%s.%s=%s" % (config, name, k, ' '.join("'" + x.replace("'", "'\\''") + "'" for x in vals)))
    return '\n'.join(out) + '\n'


def peer(name, group, srv, endpoint, pub_tag, priv, addr='10.5.0.2/32', extra=()):
    opts = [('group_id', group), ('name', srv), ('end_point', endpoint), ('public_key', fake_key(pub_tag)),
            ('private_key', priv), ('address_v4', addr), ('dns', ['103.86.96.100', '103.86.99.100']), ('mtu', '1420'),
            ('persistent_keepalive', '25')]
    return (name, 'peers', opts + list(extra))


NETWORK = show('network', [
    ('lan', 'interface', [('proto', 'static'), ('device', 'br-lan')]),
    ('wan', 'interface', [('proto', 'dhcp')]),
    ('wgclient1', 'interface', [('proto', 'wgclient'), ('config', 'peer_2001')]),
    ('wgclient2', 'interface', [('proto', 'wgclient'), ('config', 'peer_3001'), ('auto', '1')]),
    ('ovpnclient1', 'interface', [('proto', 'ovpnclient'), ('config', '1_2'), ('auto', '0')]),
])
WIREGUARD = show('wireguard', [
    ('group_1', 'groups', [('group_name', 'NordVPN')]),
    # stage A (T8): endpoints are IPv4 literals (documentation addresses); a name is refused (VPN-OWN-104, peer_3006)
    peer('peer_2001', '1', 'de1554.nordvpn.com', '203.0.113.54:51820', 'pubDE1554', PRIV_A),
    peer('peer_2002', '1', 'de1555.nordvpn.com', '198.51.100.7:51820', 'pubDE1555', PRIV_A),
    peer('peer_2003', '1', 'ua10.nordvpn.com', '203.0.113.110:51820', 'pubUA10', PRIV_A),
    peer('peer_2004', '1', 'de1600.nordvpn.com', 'berlin.de.wg.nordhold.net:51820', 'pubDE1600', PRIV_A),
    peer('peer_2005', '1', 'de1554.nordvpn.com', '203.0.113.54:51821', 'pubDE1554', PRIV_A),
    peer('peer_2006', '1', 'de1556.nordvpn.com', '203.0.113.56:51820', 'pubDE1556', 'notakey'),
    peer('peer_2007', '1', 'de1557.nordvpn.com', '203.0.113.57:51820', 'pubDE1557', PRIV_A),
    peer('peer_2008', '1', 'de1555.nordvpn.com', '198.51.100.7:51820', 'pubDE1555', PRIV_A),
    peer('peer_3001', '2', 'Office one', '198.51.100.21:51820', 'pubOFF1', PRIV_B, '10.7.0.2',
         [('presharedkey', PSK_B), ('country', 'NL')]),
    peer('peer_3002', '2', 'x;reboot', '198.51.100.22:51820', 'pubOFF2', PRIV_B, '10.7.0.2'),
    peer('peer_3003', '2', 'Office two', '198.51.100.23:4500', 'pubOFF3', PRIV_C, '10.7.0.9/32', [('country', 'nl')]),
    peer('peer_3004', '2', 'Office bad ep', '198.51.100.24:99999', 'pubOFF4', PRIV_B),
    peer('peer_3005', '2', 'Office bad addr', '198.51.100.25:51820', 'pubOFF5', PRIV_B, '10.7.0.300/32'),
    peer('peer_3006', '2', 'Office by name', 'vpn6.example.net:51820', 'pubOFF6', PRIV_B, '10.7.0.2', [('country', 'NL')]),
])
ROUTE_POLICY = show('route_policy', [
    ('r1', 'rule', [('enabled', '1'), ('killswitch', '1'), ('via_type', 'wireguard'), ('via', 'wgclient1'),
                    ('peer_id', '2001'), ('group_id', '1'), ('mark', '0x1000')]),
    ('r2', 'rule', [('enabled', '1'), ('killswitch', '1'), ('via_type', 'openvpn'), ('via', 'ovpnclient1'),
                    ('client_id', '2'), ('group_id', '1')]),
    ('r3', 'rule', [('enabled', '1'), ('killswitch', '1'), ('via', 'wgclient2'), ('mark', '0x2000'), ('tunnel_id', '7749'),
                    ('to_type', 'ipset'), ('to_manual', '1'), ('to', 'dst_net7749'),
                    ('to_list_external', '/etc/domain_mac_list/dst_net7749')]),
    ('r4', 'rule', [('enabled', '1'), ('via', 'wgclient1'), ('from_type', 'ip'), ('from', '192.168.8.50')]),
    # -73 indep: a rule switched off in GL is still data (VPN-OWN-172); this one names the pair's own client - the channels stay as they were
    ('r5', 'rule', [('enabled', '0'), ('via', 'wgclient1')]),
    ('r6', 'rule', [('enabled', '1'), ('via', 'wgclient1'), ('to_type', 'ipset'), ('to', 'dst_net9001'),
                    ('to_list_external', '/etc/../etc/passwd')]),
])
ROUTE_POLICY_2PAIR = show('route_policy', [
    ('r1', 'rule', [('enabled', '1'), ('via', 'wgclient1'), ('killswitch', '1')]),
    ('r2', 'rule', [('enabled', '1'), ('via', 'wgclient2'), ('killswitch', '1')]),
])
TEXTS = {'network': NETWORK, 'wireguard': WIREGUARD, 'ovpnclient': '', 'route_policy': ROUTE_POLICY}
TEXTS_2PAIR = {'network': NETWORK, 'wireguard': WIREGUARD, 'ovpnclient': '', 'route_policy': ROUTE_POLICY_2PAIR}

UCI_TEXTS = [
    "a.b=c\na.b.x='1'\na.b.l='p' 'q r'\na.b.q='it'\\''s'\n",
    "junk line\n=x\na.b=c\na.b=c\na.zz.k='v'\na.b.k=bare\n",
    "", "a.b=c\r\na.b.k='v'\r\n", "a.b-c=d\na.b='x y'\n", "a.b=c\na.b..k='v'\na.b.k='1'\na.b.k='2'\n",
]

IMPORTS = [
    {'texts': TEXTS, 'opts': {}},
    {'texts': TEXTS_2PAIR, 'opts': {'country_mode': 'any'}},
    {'texts': {}, 'opts': {}},
    {'texts': {'network': NETWORK, 'wireguard': 'garbage\n', 'route_policy': ROUTE_POLICY_2PAIR}, 'opts': None},
    {'texts': dict(TEXTS, wireguard=WIREGUARD.replace("wireguard.peer_3001.country='NL'\n", '')), 'opts': {}},
    {'texts': dict(TEXTS, route_policy=show('route_policy', [
        ('r1', 'rule', [('enabled', '1'), ('via', 'wgclient1')]),
        ('r2', 'rule', [('enabled', '1'), ('via', 'wgclient9')]),
        ('r3', 'rule', [('enabled', '1'), ('via', 'wgclient2'), ('to_type', 'ipset'), ('to', 'dst_a')]),
        ('r4', 'rule', [('enabled', '1'), ('via', 'wgclient2'), ('to_type', 'ipset'), ('to', 'dst_b')]),
        ('r5', 'rule', [('enabled', '1'), ('via', 'wgclient2'), ('to_type', 'ipset'), ('to', 'bad-name')]),
        ('r6', 'rule', [('enabled', '1'), ('via', 'wgclient1'), ('to_type', 'domain'), ('to', 'x.example')]),
    ])), 'opts': {}},
]

VALIDATORS = {
    'ipv4': ['1.2.3.4', '01.2.3.4', '0.1.2.3', '127.0.0.1', '224.0.0.1', '169.254.1.1', '169.253.1.1', '255.1.1.1',
             '1.2.3', '1.2.3.4.5', '1.2.3.256', ' 1.2.3.4', '', None, '9.9.9.9'],
    'endpoint': ['a.example:51820', 'A.Example:1', '198.51.100.7:65535', 'x.example:0', 'x.example:65536',
                 'x.example', 'x.example:1:2', '[::1]:51820', 'x_y.example:51820', '-a.example:1', 'a-.example:1',
                 'example:51820', '1.2.3:51820', 'a.example:0051820', 'a.example:', None],
    'address': ['10.5.0.2', '10.5.0.2/32', '10.5.0.2/0', '10.5.0.2/33', '10.5.0.2/', '10.5.0.2/08', 'x/32', None],
    'key': [fake_key('k'), fake_key('k')[:-2] + 'B=', fake_key('k')[:-1], fake_key('k') + 'A', 'short=', None,
            fake_key('k')[:-3] + '!A='],
    'place': [['de1554.nordvpn.com', 'de1554.nordvpn.com', None], ['x', 'berlin.de.wg.nordhold.net', None],
              ['Office', 'vpn.example.net', 'NL'], ['de-fra-wg-001.relays.example', None, None],
              ['de1600.nordvpn.com', 'berlin.de.wg.nordhold.net', None], [None, None, 'xyz'],
              ['ua10.nordvpn.com', 'frankfurt.de.wg.nordhold.net', None], ['de123456.nordvpn.com', None, None]],
}


NL = chr(10)
JUNK = ["'", chr(92), ';', '$(id)', '`x`', chr(9), ' ', '0', '..', ':', '/', 'peer_', '=', chr(13)]


def fuzz_texts(n=40, seed=20261121):
    """Seeded mutations of the GL texts (lines dropped, doubled, swapped, values cut or given hostile characters): the twins
    must agree on every one and never raise."""
    import random
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        texts = {}
        for cfg, text in (('network', NETWORK), ('wireguard', WIREGUARD), ('route_policy', ROUTE_POLICY)):
            lines = text.split(NL)
            for _ in range(rnd.randint(0, 6)):
                if not lines:
                    lines = ['']
                op = rnd.randint(0, 4)
                i = rnd.randrange(len(lines))
                if op == 0:
                    del lines[i]
                elif op == 1:
                    lines.insert(i, lines[i])
                elif op == 2:
                    j = rnd.randrange(len(lines))
                    lines[i], lines[j] = lines[j], lines[i]
                elif op == 3 and lines[i]:
                    k = rnd.randrange(len(lines[i]))
                    lines[i] = lines[i][:k] + rnd.choice(JUNK) + lines[i][k:]
                elif lines[i]:
                    lines[i] = lines[i][:rnd.randrange(len(lines[i]))]
            texts[cfg] = NL.join(lines)
        out.append({'texts': texts, 'opts': {'country_mode': rnd.choice(['strict', 'any'])}})
    return out


def run_validators():
    out = {}
    out['ipv4'] = [ov_import.ipv4(v) for v in VALIDATORS['ipv4']]
    out['endpoint'] = [list(ov_import.endpoint(v)) if ov_import.endpoint(v) else None for v in VALIDATORS['endpoint']]
    out['address'] = [ov_import.address(v) for v in VALIDATORS['address']]
    out['key'] = [ov_import.valid_key(v) for v in VALIDATORS['key']]
    out['place'] = [list(ov_import.place(*v)) for v in VALIDATORS['place']]
    return out


def model_of(i):
    return ov_import.import_gl(IMPORTS[i]['texts'], IMPORTS[i]['opts'])[0]


SELECTS = [
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100, 'blocked': {'s2': 200}}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 300, 'blocked': {'s2': 200}}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100, 'blocked': {'s2': 200, 's6': 150, 's5': 999}}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100, 'target': 's1'}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100, 'target': 's4'}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 100, 'target': 's99'}},
    {'import': 0, 'tunnel': 't2', 'facts': {'now': 100}},
    {'import': 0, 'tunnel': 't9', 'facts': {}},
    {'import': 1, 'tunnel': 't1', 'facts': {'now': 5}},
    {'import': 0, 'tunnel': 't1', 'facts': None},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 1, 'avoid_hosts': ['198.51.100.7']}},
    {'import': 0, 'tunnel': 't1', 'facts': {'now': 1, 'avoid_hosts': ['198.51.100.7', '203.0.113.57'],
                                            'blocked': {'s5': 9}}},
]


def scenario_plans():
    """[(name, desired, observed)] built only from the public API (the Lua driver rebuilds the same chain)."""
    m0 = model_of(0)
    d0 = ov_model.desired(m0)
    obs0 = ov_plan.after(d0)
    sel = ov_model.select_server(m0, 't1', {'now': 1})
    m_srv = ov_model.apply_server(m0, 't1', sel['to'])
    sel2 = ov_model.select_server(m0, 't2', {'now': 1})
    m_id = ov_model.apply_server(m0, 't2', sel2['to'])
    m1 = model_of(1)
    d1 = ov_model.desired(m1)
    m1s, _ = ov_model.switch_member(m1, 'c1', 't2')
    empty = {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
    return [
        ('boot', d0, None),
        ('noop', d0, obs0),
        ('server-change', ov_model.desired(m_srv), obs0),
        ('identity-change', ov_model.desired(m_id), obs0),
        ('pair-switch', ov_model.desired(m1s), ov_plan.after(d1)),
        ('teardown', empty, obs0),
        ('teardown-nothing', empty, None),
        ('model0-to-model1', d1, obs0),
        ('boot-pair-first', ov_model.desired(m0, ['c1']), None),
        ('boot-then-lanes', d0, ov_plan.after(ov_model.desired(m0, ['c1']))),
        ('two-hot-pair', d1, None),
        ('boot-fail-closed', d0, None),
    ]


FAIL_CLOSED = ('boot-fail-closed',)   # built with ov_plan.build(..., fail_closed=True): the mode is on, GL is off (Nano D1)


def build_plan(name, d, o):
    return ov_plan.build(d, o, name in FAIL_CLOSED)


SWITCHES = [['c1', 't2'], ['c1', 't1'], ['c1', 't9'], ['c9', 't1'], ['c2', 't1']]

JOURNAL_SEQS = [
    {'plan': 'server-change', 'ops': [['done', 1], ['done', 2], ['fail', 3]]},
    {'plan': 'server-change', 'ops': [['done', 1], ['done', 3]]},
    {'plan': 'boot', 'ops': [['done', 1], ['done', 2], ['done', 3], ['fail', 4], ['rolled', True]]},
    {'plan': 'noop', 'ops': [['commit']]},
    {'plan': 'teardown', 'ops': [['done', 1], ['fail', 2], ['rolled', False]]},
    {'plan': 'server-change', 'ops': [['commit']]},
    {'plan': 'teardown', 'ops': [['done', 1], ['done', 2], ['done', 3], ['done', 4], ['done', 5], ['done', 6], ['done', 7],
                                 ['done', 8], ['fail', 9]]},
    {'plan': 'teardown', 'ops': [['done', 1], ['done', 2], ['done', 3], ['done', 4], ['done', 5], ['done', 6], ['done', 7],
                                 ['fail', 8]]},
    {'plan': 'model0-to-model1', 'ops': [['done', 1], ['fail', 2]]},
    {'plan': 'gl-restore', 'kind': 'gl-restore', 'ops': [['done', 1], ['done', 2], ['done', 3], ['fail', 4], ['rolled', True]]},
    {'plan': 'boot-fail-closed', 'ops': [['done', 1], ['done', 2], ['fail', 3]]},
]
BOOTS = [
    [{'schema': 1, 'boot': 'b1', 't0': 5, 'phase': 'APPLYING', 'total': 3, 'done': 1, 'failed': 'x', 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'ROLLING-BACK', 'total': 3, 'done': 2, 'failed': 1, 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'ROLLING-BACK', 'total': 3, 'done': 1, 'failed': 2.5, 'kind': 'apply'}, 'b1'],
    [None, 'b1'],
    [{'schema': 1, 'boot': 'b1', 't0': 5, 'phase': 'APPLYING', 'total': 3, 'done': 1, 'failed': None, 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b1', 't0': 5, 'phase': 'COMMITTED', 'total': 3, 'done': 3, 'failed': None, 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'APPLYING', 'total': 3, 'done': 1, 'failed': None, 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'APPLYING', 'total': 3, 'done': 1, 'failed': None, 'kind': 'gl-off'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'COMMITTED', 'total': 3, 'done': 3, 'failed': None, 'kind': 'apply'}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'ROLLBACK-INCOMPLETE', 'total': 3, 'done': 1, 'failed': 2,
      'kind': 'apply'}, 'b1'],
    [{'schema': 2}, 'b1'],
    [{'schema': 1, 'boot': 'b0', 't0': 5, 'phase': 'APPLYING', 'total': 3, 'done': 4, 'failed': None, 'kind': 'apply'}, 'b1'],
]
LINES = [
    ['VPN-OWN-021', [['n', 3], ['total', 9], ['argv', 'ip route replace'], ['ok', True], ['x', None]]],
    ['VPN-OWN-012', [['tunnel', 't1'], ['from', 's1'], ['to', 's2'], ['why', 'a;b$c\nd']]],
    ['VPN-OWN-001', []],
    ['VPN-OWN-020', [['start', 123.0], ['x', 2.5], ['n', -4]]],
    # O21 (136 review): a non-integer needing more than 14 digits - both twins write '%.14g' (Python repr gave 0.3333333333333333)
    ['VPN-OWN-020', [['r', 1 / 3], ['big', 123456.78901234567], ['tiny', 1e-20], ['neg', -0.1], ['inf', float('inf')]]],
]
GL_NET = show('network', [
    ('wgclient1', 'interface', [('proto', 'wgclient'), ('config', 'peer_2001')]),
    ('wgclient2', 'interface', [('proto', 'wgclient'), ('auto', '1')]),
    ('ovpnclient1', 'interface', [('proto', 'ovpnclient'), ('auto', '0')]),
    ('wgclientX', 'interface', [('proto', 'wgclient')]),
    ('lan', 'interface', [('proto', 'static')]),
])
GL_CASES = [
    {'network': GL_NET, 'links': ['S99vpn-client', 'K10vpn-client', 'S99other', 'S9vpn-client'], 'up': ['wgclient1', 'lan']},
    {'network': GL_NET, 'links': [], 'up': []},
]


def journal_run(seq, plans):
    plan = plans[seq['plan']]
    j = ov_journal.begin(plan, 'b1', 7, seq.get('kind', 'apply'))
    trail = [[ov_journal.C('OWN-JOURNAL-BEGIN'), j]]
    for op in seq['ops']:
        if op[0] == 'done':
            j, code = ov_journal.step_done(j, op[1])
        elif op[0] == 'fail':
            j, code = ov_journal.step_failed(j, op[1])
        elif op[0] == 'commit':
            j, code = ov_journal.commit(j)
        else:
            j, code = ov_journal.rolled_back(j, op[1])
        trail.append([code, j])
    return {'trail': trail, 'rollback': ov_journal.rollback(plan, j), 'complete': ov_journal.rollback_complete(plan, j)}


def build():
    plans = {}
    plan_out = []
    for name, d, o in scenario_plans():
        p = build_plan(name, d, o)
        plans[name] = p
        plan_out.append({'name': name, 'desired': d, 'observed': o, 'fail_closed': name in FAIL_CLOSED, 'plan': p,
                         'after': ov_plan.after(d)})
    m0, m1 = model_of(0), model_of(1)
    secs, _ = ov_uci.parse_show(GL_CASES[0]['network'])
    plans['gl-restore'] = ov_plan.gl_restore_steps(ov_plan.gl_backup(secs, GL_CASES[0]['links'], GL_CASES[0]['up']),
                                                   ov_plan.after(ov_model.desired(m0)))
    gl = []
    for g in GL_CASES:
        secs, _ = ov_uci.parse_show(g['network'])
        b = ov_plan.gl_backup(secs, g['links'], g['up'])
        gl.append({'input': g, 'backup': b, 'off': ov_plan.gl_off_steps(b),
                   'restore': ov_plan.gl_restore_steps(b, ov_plan.after(ov_model.desired(m0)))})
    gl.append({'input': None, 'backup': None, 'off': ov_plan.gl_off_steps({'schema': 9}),
               'restore': ov_plan.gl_restore_steps(None, None)})
    imports = []
    for i, c in enumerate(IMPORTS + fuzz_texts()):
        model, secrets = ov_import.import_gl(c['texts'], c['opts'])
        imports.append({'input': c, 'model': model, 'secret_refs': sorted(secrets), 'desired': ov_model.desired(model)})
    return {
        '_about': 'Shared cases of the own VPN module core (stage 1). Generated by gen_ov_cases.py - do not edit by hand.',
        'uci': [{'text': t, 'out': list(ov_uci.parse_show(t))} for t in UCI_TEXTS],
        'validators': {'input': VALIDATORS, 'out': run_validators()},
        'imports': imports,
        'selects': [dict(s, out=ov_model.select_server(model_of(s['import']), s['tunnel'], s['facts'])) for s in SELECTS],
        'switches': [{'import': 1, 'args': s, 'out': list(ov_model.switch_member(m1, s[0], s[1]))} for s in SWITCHES],
        'plans': plan_out,
        'journal': [dict(s, out=journal_run(s, plans)) for s in JOURNAL_SEQS],
        'boots': [{'input': b, 'out': ov_journal.on_boot(b[0], b[1])} for b in BOOTS],
        'lines': [{'input': l, 'out': ov_journal.line(l[0], l[1])} for l in LINES],
        'gl': gl,
    }


if __name__ == '__main__':
    data = build()
    (HERE / 'ov_cases.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                       encoding='utf-8', newline='\n')
    print('ov_cases.json: %d imports, %d plans, %d selects' % (len(data['imports']), len(data['plans']),
                                                               len(data['selects'])))
