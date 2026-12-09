# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 ovpn import (owner 30.11, BACKLOG-110 items 30 + 28): a .ovpn of a NEW provider / account on the page «Servers and
lines» (a new OpenVPN profile + the login from the page's form, the secrets only in secrets.json) and the PROVIDER PROFILE of an account
(the provider detected from the CA / the server names / the file name, the owner's override, the login pace marks, the enforced limit of
simultaneous sessions of the account - Proton Free 1).
  OI-1  provider detection (names, the CA's subject in its decoded DER, Proton FREE plan), limits, the ONE table (no pace of its own until the
        owner decides: the module's settings run), account_cfg, provider_view
  OI-2  the preview of a Proton-like .ovpn (1 IP, 5 ports UDP, AES-256-GCM, tls-crypt, bare auth-user-pass): one new account (one group),
        login needed, no secret in the rows; a file with its own login; a Mullvad file warns (VPN-OWN-582); a known host is a duplicate
  OI-3  the edit: one new entry (vN / ovoN, in no line, its hosts its own list), the login only in the secrets, VPN-OWN-580 once; no login
        = VPN-OWN-581 (login / login_bad), a Proton suffix +b:0 is fine; the same account again is reused, never a twin; a later upload of
        the same file finds the account (duplicates, never a new profile)
  OI-4  the op provider (override / auto / a bad value) and the page's view of the profiles (provider, pace, sessions, marks)
  OI-5  the session limit of the account in ov_ovpn.may_try (a new session only) and in the executor (ov_ovrun.Tunnel facts)
  OI-6  the RPC of both twins: parse -> edit with the login -> secrets.json only, nothing secret in the answers or the events log
Python is the reference; every pure call is replayed on the Lua twin (ov_driver_srv.lua) and must be equal."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovrun  # noqa: E402
import test_ov_srv as srv  # noqa: E402

C = ov_codes.code
LUA = srv.LUA
USER, PASS = 'tester+b:0', 'fake-pass-1'  # fake test login (a Proton-style suffix); never a real credential


def pem(subject):
    """A fake certificate whose decoded bytes carry the subject words (the detection reads the DER bytes)."""
    der = b'\x30\x82\x01\x0a' + subject.encode('ascii') + bytes(range(40))
    body = base64.b64encode(der).decode('ascii')
    return '-----BEGIN CERTIFICATE-----\n' + '\n'.join(body[i:i + 64] for i in range(0, len(body), 64)) + '\n-----END CERTIFICATE-----\n'


PCA = pem('ProtonVPN Root CA')
TLSC = '-----BEGIN OpenVPN Static key V1-----\nccc\n-----END OpenVPN Static key V1-----\n'  # a fake static key


def proton(ip='198.51.100.181', ports=(5060, 4569, 1194, 80, 51820), ca=PCA, extra=''):
    """The shape of the real Proton CH-FREE#1 file (private/secrets-local, never committed): 1 IP, 5 ports UDP, AES-256-GCM, tls-crypt,
    a bare auth-user-pass; the comment lines (they hold the login) are not in it."""
    return ('client\ndev tun\nproto udp\n\n' + ''.join('remote %s %d\n' % (ip, p) for p in ports) +
            '\nremote-random\nresolv-retry infinite\nnobind\n\ncipher AES-256-GCM\n\nsetenv CLIENT_CERT 0\ntun-mtu 1500\nmssfix 0\n'
            'persist-key\npersist-tun\n\nreneg-sec 0\n\nremote-cert-tls server\nauth-user-pass\n%s\n<ca>\n%s</ca>\n\n<tls-crypt>\n%s</tls-crypt>\n'
            % (extra, ca, TLSC))


def mullvad():
    return proton(ip='198.51.100.190', ports=(1194,), ca=pem('Mullvad Root CA v2'))


class OI1Provider(srv.Twin):
    def test_detect(self):
        for names, ca, want in ((['proton-ch-free-1.udp.ovpn'], None, ['proton', 'free']), (['de1043.nordvpn.com'], None, ['nordvpn', None]),
                                (['CN=de1043.nordvpn.com'], None, ['nordvpn', None]), (['x.ovpn'], PCA, ['proton', None]),
                                (['CH-FREE#1.ovpn'], PCA, ['proton', 'free']), (['se-got.ovpn'], pem('Mullvad Root CA v2'), ['mullvad', None]),
                                (['x.ovpn'], pem('Some Other CA'), ['other', None]), ([], None, ['other', None]), (['PROTONVPN.ovpn'], None, ['proton', None]),
                                (['nl.mullvad.net'], PCA, ['mullvad', None])):
            self.assertEqual(self.call('ov_ovpn.provider_detect', names, ca), want, names)
        self.assertEqual(self.call('ov_ovpn.b64_text', 'QUJD\nRA=='), 'ABCD')
        self.assertEqual(self.call('ov_ovpn.b64_text', '-----BEGIN-----\nQUJ'), 'AB')

    def test_entry_and_limits(self):
        nord = srv.entry('v1', [srv.host('198.51.100.1', name='de1043.nordvpn.com')])
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', nord), {'id': 'nordvpn', 'plan': None, 'by': 'auto'})
        bare = srv.entry('v2', [srv.host('198.51.100.2')])
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', bare)['id'], 'other')
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', bare, PCA)['id'], 'proton')
        made = dict(bare, provider_auto={'id': 'proton', 'plan': 'free'})
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', made), {'id': 'proton', 'plan': 'free', 'by': 'file'})
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', dict(made, provider={'id': 'proton', 'plan': 'plus'})),
                         {'id': 'proton', 'plan': 'plus', 'by': 'user'})
        self.assertEqual(self.call('ov_ovpn.provider_of_entry', dict(made, provider={'id': 'evil'}))['by'], 'file')
        lim = {p: self.call('ov_ovpn.limits', {'id': p, 'plan': pl}) for p, pl in (('nordvpn', None), ('proton', None), ('mullvad', None), ('other', None))}
        self.assertEqual([lim[p]['sessions'] for p in ('nordvpn', 'proton', 'mullvad', 'other')], [2, 1, 5, 2])  # a12-111 onesession (owner 01.12); rc4 (owner 02.12): NordVPN / unknown 2
        self.assertEqual(self.call('ov_ovpn.limits', {'id': 'proton', 'plan': 'plus'})['sessions'], 10)
        self.assertEqual((lim['proton']['plan_known'], lim['nordvpn']['plan_known']), (False, True))
        self.assertEqual((lim['mullvad']['ovpn'], lim['mullvad']['ovpn_end']), (False, '15.01.2026'))
        # owner 30.11 ~22:15: the timings wait for the owner - NO pace of the table runs; the measurement is information only
        n = lim['nordvpn']
        self.assertEqual((n['pace'], n['window'], n['gap'], n['decided'], n['pace_mark'], n['info_pace'], n['info_gap'], n['info_src']),
                         (None, None, None, False, 'measured', 5, 60, 'NordVPN OpenVPN, 30.11.2026, -109, MT3000'))
        self.assertEqual([lim[p]['pace_mark'] for p in ('proton', 'mullvad', 'other')], ['none'] * 3)
        for p in lim:
            self.assertEqual(self.call('ov_ovpn.account_cfg', {'login_gap': 0}, lim[p]), {'login_gap': 0})
        v = self.call('ov_ovpn.provider_view', nord, {'login_pace': 4})
        self.assertEqual((v['pace_now'], v['window_now'], v['gap_now'], v['pace_by']), (4, 600, 120, 'settings'))
        v = self.call('ov_ovpn.provider_view', bare, None, PCA)
        self.assertEqual((v['provider'], v['pace_now'], v['gap_now'], v['sessions'], v['pace_by']), ('proton', 6, 120, 1, 'settings'))

    def test_decided_table_value_is_one_line(self):
        """When the owner decides, a number in the ONE table runs (an owner's own setting still wins) - the Python reference only."""
        keep = dict(ov_ovpn.PROVIDERS['proton'])
        try:
            ov_ovpn.PROVIDERS['proton'].update(pace=3, window=600, gap=180)
            lim = ov_ovpn.limits({'id': 'proton'})
            self.assertEqual(ov_ovpn.account_cfg({}, lim), {'login_pace': 3, 'login_window': 600, 'login_gap': 180})
            self.assertEqual(ov_ovpn.account_cfg({'login_pace': 5}, lim)['login_pace'], 5)
            self.assertEqual(ov_ovpn.provider_view({'provider': {'id': 'proton'}})['pace_by'], 'provider')
        finally:
            ov_ovpn.PROVIDERS['proton'] = keep


class OI2Preview(srv.Twin):
    def test_new_provider(self):
        files = [['proton-ch-free-1.udp.ovpn', srv.hx(proton())], ['second.ovpn', srv.hx(proton(ip='198.51.100.182', ports=(1194,)))],
                 ['own-login.ovpn', srv.hx(proton(ip='198.51.100.183', ports=(443,), extra='<auth-user-pass>\nfile-user\nfile-pass\n</auth-user-pass>'))],
                 ['mullvad-se.ovpn', srv.hx(mullvad())], ['x.ovpn', srv.hx(srv.ovpn(['198.51.100.1 1194'], 'de1043.nordvpn.com'))]]
        stash, rows, names = self.call('ov_upload.items', files, srv.base(), srv.USEC, {'__map__': {}})
        self.assertEqual([(r['file'], r['result'], r.get('group'), r.get('login'), r.get('provider'), r.get('plan'), r['port']) for r in rows],
                         [('proton-ch-free-1.udp.ovpn', 'new', 'p1', 'need', 'proton', 'free', p) for p in (5060, 4569, 1194, 80, 51820)] +
                         [('second.ovpn', 'new', 'p1', 'need', 'proton', 'free', 1194), ('own-login.ovpn', 'new', 'p2', 'file', 'proton', None, 443),
                          ('mullvad-se.ovpn', 'new', 'p3', 'need', 'mullvad', None, 1194), ('x.ovpn', 'dup', None, None, None, None, 1194)])
        by = {r['n']: r for r in rows}
        self.assertEqual((by[0]['account_new'], by[0].get('profile'), by[0]['code'], by[0]['transport'], by[0]['host']),
                         (True, None, C('OWN-EDIT-ADDED'), 'udp', '198.51.100.181'))
        self.assertEqual((by[0].get('warn'), by[7]['warn']), (None, C('OWN-OVPN-PROVIDER-NO-OVPN')))
        self.assertEqual(sorted(stash, key=int), [str(i) for i in range(8)])
        np = stash['0']['newprof']
        self.assertEqual((np['opts'], np['provider'], np['plan'], np['ca'], np['tls'], 'auth' in np), ({'cipher': 'AES-256-GCM', 'tls': 'crypt', 'mtu': 1500},
                         'proton', 'free', PCA, TLSC, False))
        self.assertIn('file-user', stash['6']['newprof']['auth'])
        text = json.dumps(rows)
        for secret in ('BEGIN', 'file-user', 'file-pass', 'ccc'):
            self.assertNotIn(secret, text)

    def test_the_old_refusal_is_gone(self):
        """-110: another provider's .ovpn was refused (why profile_other); -111 it is a new account."""
        stash, rows, _n = self.call('ov_upload.items', [['own.ovpn', srv.hx(srv.ovpn(['198.51.100.50'], ca=srv.CA.replace('AAA', 'ZZZ')))]],
                                    srv.base(), srv.USEC, {'__map__': {}})
        self.assertEqual([(r['result'], r.get('why'), r['account_new'], r['login']) for r in rows], [('new', None, True, 'need')])
        self.assertEqual(stash['0']['newprof']['opts'], {'cipher': 'AES-256-CBC', 'auth': 'SHA512', 'key_direction': 1, 'tls': 'auth'})


def ops_for(stash, token='T', login=True, **k):
    out = []
    for n in sorted(stash, key=int):
        o = dict({'op': 'add', 'from': {'token': token, 'n': int(n)}, 'lines': []}, **k)
        if login:
            o['login'] = {'user': USER, 'password': PASS}
        out.append(o)
    return out


class OI3Edit(srv.Twin):
    def preview(self, files, m=None, sec=None):
        stash, rows, names = self.call('ov_upload.items', files, m or srv.base(), sec or srv.USEC, {'__map__': {}})
        return stash, dict(srv.CTX_ON, resolved=names, stash={'T': {'items': stash, 'names': names}})

    def test_new_account(self):
        stash, ctx = self.preview([['proton-ch-free-1.udp.ovpn', srv.hx(proton())]])
        r = self.call('ov_servers.edit', srv.base(), srv.USEC, ops_for(stash), ctx, raw=True)
        self.assertTrue(r['ok'], r)
        self.assertEqual([x['code'] for x in r['results']], [C('OWN-OVPN-ACCOUNT-NEW')] + [C('OWN-EDIT-ADDED')] * 4)
        m = r['model']
        e = m['openvpn'][-1]
        self.assertEqual((e['id'], e['dev'], e['kind'], e['secrets'], e['cipher'], e['tls'], e['origin'], e['provider_auto'], e.get('provider')),
                         ('v3', 'ovo3', 'ovpn', 'ovpn:v3', 'AES-256-GCM', 'crypt', 'file', {'id': 'proton', 'plan': 'free'}, None))
        self.assertEqual([(s['host'], s['port'], s['proto'], s['origin']) for s in e['servers']],
                         [('198.51.100.181', p, 'udp', 'file') for p in (5060, 4569, 1194, 80, 51820)])
        self.assertFalse(any('v3' in (c.get('members') or []) for c in m['channels']))  # in no line until the owner puts it into one
        self.assertEqual(r['secrets']['ovpn:v3'], {'ca': PCA, 'tls': TLSC, 'user': USER, 'password': PASS})
        self.assertNotIn(PASS, json.dumps(m))
        self.assertNotIn(USER, json.dumps(m))
        # the same file again: the account is found (no login in the file), every host a duplicate - never a second profile
        sec = r['secrets']
        stash2, rows2, _n = self.call('ov_upload.items', [['again.ovpn', srv.hx(proton())]], m, sec, {'__map__': {}})
        self.assertEqual([(x['result'], x.get('profile'), x.get('dup')) for x in rows2], [('dup', 'v3', h['id']) for h in e['servers']])
        self.assertEqual(stash2, {})

    def test_login_needed_and_bad(self):
        stash, ctx = self.preview([['p.ovpn', srv.hx(proton(ports=(1194,)))]])
        for login, why in ((None, 'login'), ({'user': USER}, 'login'), ({'user': USER, 'password': ''}, 'login'),
                           ({'user': 'a\nb', 'password': PASS}, 'login_bad'), ({'user': USER, 'password': 'x' * 300}, 'login_bad')):
            op = ops_for(stash, login=False)[0]
            if login is not None:
                op['login'] = login
            r = self.call('ov_servers.edit', srv.base(), srv.USEC, [op], ctx, raw=True)
            self.assertFalse(r['ok'])
            self.assertEqual((r['errors'][0]['code'], r['errors'][0]['why'], r['errors'][0]['field']), (C('OWN-OVPN-LOGIN-NEEDED'), why, 'login'))
            self.assertNotIn(PASS, json.dumps(r))

    def test_file_login_and_reuse_and_override(self):
        stash, ctx = self.preview([['a.ovpn', srv.hx(proton(ports=(1194,), extra='<auth-user-pass>\nfile-user\nfile-pass\n</auth-user-pass>'))]])
        r = self.call('ov_servers.edit', srv.base(), srv.USEC, ops_for(stash, login=False, provider='proton', plan='plus'), ctx, raw=True)
        self.assertTrue(r['ok'], r)
        e = r['model']['openvpn'][-1]
        self.assertEqual((r['secrets']['ovpn:' + e['id']]['user'], e['provider']), ('file-user', {'id': 'proton', 'plan': 'plus'}))
        # two uploads of one account in one batch (two tokens): ONE new entry
        s1, _r1, n1 = self.call('ov_upload.items', [['p1.ovpn', srv.hx(proton(ports=(1194,)))]], srv.base(), srv.USEC, {'__map__': {}})
        s2, _r2, n2 = self.call('ov_upload.items', [['p2.ovpn', srv.hx(proton(ip='198.51.100.182', ports=(1194,)))]], srv.base(), srv.USEC, {'__map__': {}})
        ctx = dict(srv.CTX_ON, resolved={}, stash={'A': {'items': s1, 'names': n1}, 'B': {'items': s2, 'names': n2}})
        r = self.call('ov_servers.edit', srv.base(), srv.USEC, ops_for(s1, 'A') + ops_for(s2, 'B'), ctx, raw=True)
        self.assertTrue(r['ok'], r)
        self.assertEqual(([e['id'] for e in r['model']['openvpn']], [x['code'] for x in r['results']]),
                         (['v1', 'v2', 'v3'], [C('OWN-OVPN-ACCOUNT-NEW'), C('OWN-EDIT-ADDED')]))
        self.assertEqual(len(r['model']['openvpn'][-1]['servers']), 2)
        # another login of the same provider = another account
        ops = ops_for(s1, 'A') + [dict(ops_for(s2, 'B')[0], login={'user': 'other', 'password': PASS})]
        r = self.call('ov_servers.edit', srv.base(), srv.USEC, ops, ctx, raw=True)
        self.assertEqual([e['id'] for e in r['model']['openvpn']], ['v1', 'v2', 'v3', 'v4'])
        # a line of ANOTHER profile never takes a host of the new account; a manual add never brings a profile of its own
        bad = self.call('ov_servers.edit', srv.base(), srv.USEC, [dict(ops_for(s1, 'A')[0], lines=['v1'])], ctx, raw=True)
        self.assertEqual(bad['errors'][0]['why'], 'profile')
        man = self.call('ov_servers.edit', srv.base(), srv.USEC, [{'op': 'add', 'proto': 'ovpn', 'host': '198.51.100.9', 'port': 1, 'transport': 'udp',
                                                                    'newprof': s1['0']['newprof'], 'login': {'user': USER, 'password': PASS}, 'lines': []}], ctx, raw=True)
        self.assertEqual(man['errors'][0]['why'], 'profile')


class OI4Provider(srv.Twin):
    def test_op_and_view(self):
        m = srv.base()
        r = self.call('ov_servers.edit', m, srv.USEC, [{'op': 'provider', 'profile': 'v2', 'provider': 'proton', 'plan': 'plus'}], srv.CTX_ON, raw=True)
        self.assertTrue(r['ok'], r)
        self.assertEqual((r['results'][0]['code'], r['model']['openvpn'][1]['provider']), (C('OWN-OVPN-PROVIDER-SET'), {'id': 'proton', 'plan': 'plus'}))
        r2 = self.call('ov_servers.edit', r['model'], srv.USEC, [{'op': 'provider', 'profile': 'v2', 'provider': 'auto'}], srv.CTX_ON, raw=True)
        self.assertNotIn('provider', r2['model']['openvpn'][1])
        r3 = self.call('ov_servers.edit', m, srv.USEC, [{'op': 'provider', 'profile': 'v1', 'provider': 'nordvpn', 'plan': 'free'}], srv.CTX_ON, raw=True)
        self.assertEqual(r3['model']['openvpn'][0]['provider'], {'id': 'nordvpn'})  # a plan only for Proton
        for op, why in (({'provider': 'evil'}, 'form'), ({'provider': 'proton', 'plan': 'gold'}, 'form'), ({'profile': 'v9', 'provider': 'proton'}, 'unknown')):
            bad = self.call('ov_servers.edit', m, srv.USEC, [dict({'op': 'provider', 'profile': 'v1'}, **op)], srv.CTX_ON, raw=True)
            self.assertEqual(bad['errors'][0]['why'], why)
        v = self.call('ov_servers.view', r['model'], {'mode': 'off', 'now': 1000, 'ctl': ov_ctl.prune({}, 1000, None), 'login': ['v1', 'v2'],
                                                      'ovpn_cfg': {'login_pace': 4}, 'ovpn_ca': {'v1': PCA}})
        p = {x['id']: x for x in v['profiles']}
        self.assertEqual((p['v1']['provider']['provider'], p['v1']['provider']['by'], p['v1']['origin']), ('nordvpn', 'auto', 'gl'))  # names first
        self.assertEqual((p['v2']['provider']['provider'], p['v2']['provider']['plan'], p['v2']['provider']['sessions'], p['v2']['provider']['by'],
                          p['v2']['provider']['pace_now'], p['v2']['provider']['pace_by']), ('proton', 'plus', 10, 'user', 4, 'settings'))


class OI5Sessions(srv.Twin):
    def test_may_try(self):
        for f, want in (({'acct_max': 1, 'acct_open': 1, 'acct_new': True}, [False, C('OWN-OVPN-ACCT-SESSIONS'), 1020]),
                        ({'acct_max': 1, 'acct_open': 0, 'acct_new': True}, [True, None, None]),
                        ({'acct_max': 1, 'acct_open': 1, 'acct_new': False}, [True, None, None]),   # a host change: break-before-make
                        ({'acct_max': None, 'acct_open': 5, 'acct_new': True}, [True, None, None]),
                        ({'acct_max': 10, 'acct_open': 10, 'acct_new': True}, [False, C('OWN-OVPN-ACCT-SESSIONS'), 1020])):
            self.assertEqual(self.call('ov_ovpn.may_try', {}, '198.51.100.1', 1000.5, None, f), want, f)

    def test_executor_waits(self):
        """The Tunnel of a member without a process at its account's limit never starts one: a wait (said once), no login counted."""
        e = srv.entry('v3', [srv.host('198.51.100.181', 1194)], provider_auto={'id': 'proton', 'plan': 'free'})
        t = ov_ovrun.Tunnel(e, 5201, {}, '/nonexistent', ['1.1.1.1'], io=ov_ovrun.FakeIO({}), cfg={})
        said = []
        t.log = lambda c, f: said.append((c, f.get('rule')))
        t.acct = {'max': 1, 'open': 1}
        r = t.begin(0, 1000)
        self.assertEqual((r['ok'], r['code'], r['wait'], r['retry_at']), (False, C('OWN-OVPN-ACCT-SESSIONS'), True, 1020))
        t.begin(0, 1001)
        self.assertEqual(said, [(C('OWN-OVPN-ACCT-SESSIONS'), 'session_budget')])
        self.assertEqual(t.st.get('logins') or [], [])
        self.assertIn(C('OWN-OVPN-ACCT-SESSIONS'), ov_ovrun.WAIT_CODES)


class OI6App(srv.Stage3App):
    """The upload of a new provider through the RPC of both twins: the login travels only in the edit request (stdin) into secrets.json."""

    def scenario(self, twin):
        out = []
        with tempfile.TemporaryDirectory() as d:
            conf_, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf_)
            for n, v in (('model.json', srv.base()), ('secrets.json', srv.USEC), ('mode.json', {'mode': 'on'})):
                with open(os.path.join(conf_, n), 'w') as f:
                    json.dump(v, f)

            def go(req, method='ownvpn'):
                a = self.rpc(twin, conf_, ram, req, method)
                o = dict(a, token=len(a.get('token') or ''))
                o.pop('clock', None)  # the clock of the run and the moment of the last edit differ between the two twins' runs
                if isinstance(o.get('last_edit'), dict):
                    o['last_edit'] = {k: v for k, v in o['last_edit'].items() if k != 't'}
                out.append(o)
                return a
            a = go({'action': 'parse', 'name': 'proton-ch-free-1.udp.ovpn', 'text': proton()})
            self.assertEqual((a['done'], [(x['result'], x['login'], x['provider'], x['group']) for x in a['items']]),
                             (True, [('new', 'need', 'proton', 'p1')] * 5))
            ops = [{'op': 'add', 'from': {'token': a['token'], 'n': x['n']}, 'lines': [], 'login': {'user': USER, 'password': PASS}}
                   for x in a['items']]
            e = go({'action': 'edit', 'base': 0, 'rid': 'file-0111', 'ops': ops})
            self.assertEqual((e['done'], [x['code'] for x in e['results']]), (True, [C('OWN-OVPN-ACCOUNT-NEW')] + [C('OWN-EDIT-ADDED')] * 4))
            with open(os.path.join(conf_, 'secrets.json')) as f:
                self.assertEqual({k: v for k, v in json.load(f)['ovpn:v3'].items() if k in ('user', 'password')}, {'user': USER, 'password': PASS})
            with open(os.path.join(conf_, 'model.json')) as f:
                self.assertNotIn(PASS, f.read())
            v = go({'action': 'servers_get'}, 'ownvpn_view')
            p = {x['id']: x for x in v['profiles']}
            self.assertEqual((p['v3']['login'], p['v3']['origin'], p['v3']['provider']['provider'], p['v3']['provider']['sessions'],
                              p['v3']['provider']['by']), (True, 'file', 'proton', 1, 'file'))
            pr = go({'action': 'edit', 'base': v['rev'], 'rid': 'prov-0111', 'ops': [{'op': 'provider', 'profile': 'v3', 'provider': 'proton', 'plan': 'plus'}]})
            self.assertEqual((pr['done'], pr['results'][0]['code']), (True, C('OWN-OVPN-PROVIDER-SET')))
            with open(os.path.join(ram, 'events.log'), encoding='utf-8') as f:
                log = f.read()
            self.assertIn(C('OWN-OVPN-ACCOUNT-NEW'), log)
            for secret in (PASS, USER, 'BEGIN'):
                self.assertNotIn(secret, json.dumps(out) + log)
        return out

    def test_python(self):
        self.scenario('py')

    @unittest.skipUnless(LUA, 'lua5.1 missing')
    def test_lua_twin(self):
        self.assertEqual(srv.norm(self.scenario('lua')), srv.norm(self.scenario('py')))


@unittest.skipUnless(os.path.isfile(str(HERE.parents[3] / 'secrets-local' / 'proton-ch-free-1.udp.ovpn')), 'the real sample is local only')
class OI7RealSample(unittest.TestCase):
    """The REAL Proton CH-FREE#1 file (private/secrets-local, never committed, only on the developer machine): parsed as a new Proton Free
    account, 5 hosts, nothing of the file in the rows."""

    def test_real(self):
        import ov_upload
        data = (HERE.parents[3] / 'secrets-local' / 'proton-ch-free-1.udp.ovpn').read_bytes()
        stash, rows, _n = ov_upload.items([['proton-ch-free-1.udp.ovpn', data]], srv.base(), srv.USEC, lambda h: None)
        self.assertEqual([(r['result'], r['provider'], r['plan'], r['login'], r['port']) for r in rows],
                         [('new', 'proton', 'free', 'need', p) for p in (5060, 4569, 1194, 80, 51820)])
        self.assertEqual(stash['0']['newprof']['opts'], {'cipher': 'AES-256-GCM', 'tls': 'crypt', 'mtu': 1500})


if __name__ == '__main__':
    unittest.main()
