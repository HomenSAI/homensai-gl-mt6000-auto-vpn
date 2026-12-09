# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-81 (owner 25.11: the page «Servers and lines» for real; private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md).
Stage 1: the fields of the copy (own block, stable OpenVPN host ids), the safe upgrade of an old copy, «Обновить из GL» that only adds.
Stage 2: the walk honours the owner's switches, pin, order and mode; a server taken away under the traffic leaves by the normal change.
Stage 3: the batch write «ownvpn edit» and the read answer «servers_get» (pure functions and the RPC of both twins).
Stage 4: files (.conf / .ovpn / .zip): limits, zip-slip / bomb, no secret in the answer, the keys only in secrets.json 0600.
Stage 5: lines (lane on / off, countries, fallback countries). Stage 6: the last really measured ping per server.
Python is the reference; every pure call is replayed on the Lua twin (ov_driver_srv.lua) and must be equal."""
import copy
import difflib
import importlib
import io
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_import  # noqa: E402
import ov_model  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm


def rt(v):
    return json.loads(json.dumps(v))


def special(v):
    """The arguments JSON cannot carry: {'__hex__': bytes}, {'__map__': {name: ip}} (a resolver)."""
    if isinstance(v, dict):
        if '__hex__' in v:
            return bytes.fromhex(v['__hex__'])
        if '__map__' in v:
            return v['__map__'].get
        return {k: special(x) for k, x in v.items()}
    return [special(x) for x in v] if isinstance(v, list) else v


def plain(v):
    """Answers with bytes / «no bytes» as JSON: text / absent, the same on both twins."""
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode('latin-1')
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    return v


class Twin(unittest.TestCase):
    """call(fn, args...) runs the Python function now and queues it for the Lua twin; tearDown replays the queue."""

    def setUp(self):
        self.q = []

    def call(self, fn, *args, raw=False):
        args = rt(list(args))
        mod, name = fn.split('.')
        before = rt(args)
        out = getattr(importlib.import_module(mod), name)(*special(copy.deepcopy(args)))
        out = rt(plain(list(out) if isinstance(out, tuple) else [out]))
        self.q.append((fn, before, rt(out), raw))
        return out if len(out) > 1 else out[0]

    def tearDown(self):
        if not self.q or not LUA:
            return
        r = subprocess.run([LUA, str(HERE / 'ov_driver_srv.lua'), str(LIBLUA)], capture_output=True, text=True, encoding='utf-8',
                           input=json.dumps([{'fn': f, 'args': a, 'raw': w} for f, a, _o, w in self.q]), timeout=120)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        got = json.loads(r.stdout)
        self.assertEqual(len(got), len(self.q))
        for (f, _a, o, _w), g in zip(self.q, got):
            if f == 'ov_upload.unzip' and isinstance(g[0], list):
                g[0] = [[x[0], x[1] or ('' if x[1] == '' else None)] for x in g[0]]  # «no bytes» is false in Lua
            if norm(g) != norm(o):
                a, b = (json.dumps(norm(x), sort_keys=True, indent=1).splitlines() for x in (g, o))
                diff = list(difflib.unified_diff(a, b, 'lua', 'python', n=1))[:60]
                self.fail('Lua twin differs: ' + f + chr(10) + chr(10).join(diff))


def key(sid):
    return ('P' + sid + 'A' * 43)[:42] + 'A='


def wg(sid, host, country='de', **k):
    out = {'id': sid, 'name': sid, 'host': host, 'port': 51820, 'pub': key(sid), 'psk': False, 'identity': 'i1', 'keepalive': 25,
           'country': country, 'city': None, 'usable': True, 'provider': 'nordvpn', 'source': 'x'}
    out.update(k)
    return out


def host(ip, port=1194, proto='udp', name=None, **k):
    out = {'host': ip, 'port': port, 'proto': proto}
    if name:
        out['x509'] = 'CN=' + name
    out.update(k)
    return out


def entry(tid, hosts, **k):
    out = {'id': tid, 'kind': 'ovpn', 'dev': 'ovo' + tid[1:], 'servers': hosts, 'active': 0, 'cipher': 'AES-256-CBC', 'auth': 'SHA512',
           'tls': 'auth', 'key_direction': 1, 'secrets': 'ovpn:' + tid, 'code': C('OWN-OVPN-IMPORTED'), 'gl_iface': 'ovpnclient' + tid[1:]}
    out.update(k)
    return out


def base():
    """A copy of an older build: pair WG t1 + OpenVPN v1, a WG lane t2, an OpenVPN lane member v2 that shares a host with v1."""
    return {'schema': 1, 'country_mode': 'strict',
            'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'}],
            'servers': [wg('s1', '203.0.113.1'), wg('s2', '203.0.113.2'), wg('s3', '203.0.113.3'), wg('s4', '203.0.113.4', 'ua'),
                        wg('s5', '203.0.113.5', 'ua'), wg('s6', '203.0.113.6', 'nl')],
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'identity': 'i1', 'servers': ['s1', 's2', 's3'],
                         'active': 's1', 'countries': ['de'], 'cost': 0},
                        {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'gl_iface': 'wgclient2', 'identity': 'i1', 'servers': ['s4', 's5'],
                         'active': 's4', 'countries': ['ua'], 'other': ['s6'], 'cost': 0}],
            'openvpn': [entry('v1', [host('198.51.100.1', name='de1043.nordvpn.com'), host('198.51.100.1', 443, 'tcp', 'de1043.nordvpn.com'),
                                     host('198.51.100.2', name='de1061.nordvpn.com')]),
                        entry('v2', [host('198.51.100.2', name='de1061.nordvpn.com'), host('198.51.100.9')])],
            'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'mark': None, 'targets': None, 'members': ['t1', 'v1'],
                          'active': 't1', 'primary': 't1'},
                         {'id': 'c2', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000', 'members': ['t2', 'v2'],
                          'active': 't2', 'targets': {'set': 'dst_net676', 'list': '/etc/x.list'}}],
            'notes': []}


SEC = {'key:i1': 'K' * 42 + 'A=', 'ovpn:v1': {'ca': 'CA', 'tls': 'T', 'user': 'u', 'password': 'p'},
       'ovpn:v2': {'ca': 'CA', 'tls': 'T', 'user': 'u', 'password': 'p'}}


class Stage1Model(Twin):
    def test_upgrade_old_copy(self):
        m0 = base()
        m = self.call('ov_import.upgrade', m0)
        self.assertEqual(m['own'], {'v': 1, 'rev': 0, 'next': {'s': 7, 'i': 2, 'h': 5}})  # a12-84: every id the copy holds is in own.next
        v1, v2 = m['openvpn']
        self.assertEqual([s['id'] for s in v1['servers']], ['h1', 'h2', 'h3'])
        self.assertEqual([s['id'] for s in v2['servers']], ['h3', 'h4'])  # one id per host:port:proto, in every profile
        self.assertEqual((v1['servers'][0]['name'], v1['servers'][0]['country']), ('de1043.nordvpn.com', 'de'))
        self.assertNotIn('name', v2['servers'][1])
        for k in ('servers', 'tunnels', 'channels', 'identities'):
            self.assertEqual(m[k], rt(m0)[k])  # nothing else is touched
        self.assertEqual(self.call('ov_import.upgrade', m), m)  # idempotent
        # an owner's country is not overwritten
        m['openvpn'][0]['servers'][0].update(country='nl', country_by='user')
        self.assertEqual(self.call('ov_import.upgrade', m)['openvpn'][0]['servers'][0]['country'], 'nl')

    def test_ids_never_twice(self):
        m = ov_import.upgrade(base())
        m['own']['next']['s'] = 8  # s7 existed and was removed
        fresh = {'servers': [wg('s1', '203.0.113.77', pub=key('new'))], 'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420}],
                 'tunnels': [{'id': 't1', 'kind': 'wg', 'gl_iface': 'wgclient1', 'servers': ['s1']}], 'openvpn': []}
        m2, _sec, added = self.call('ov_import.merge_new', m, SEC, fresh, {'key:i1': SEC['key:i1']})
        self.assertEqual(added, ['s8'])
        self.assertEqual(m2['own']['next']['s'], 9)

    def fresh(self):
        f = base()
        f['servers'] += [wg('s7', '203.0.113.7')]
        f['tunnels'][0]['servers'].append('s7')
        f['openvpn'][0]['servers'].append(host('198.51.100.7', name='de1077.nordvpn.com'))
        return f

    def test_refresh_only_adds(self):
        m = ov_import.upgrade(base())
        m['own'].update({'edits': True, 'order': {'wg': {'mode': 'list', 'ids': ['s3', 's2', 's1', 's4', 's5', 's6']},
                                                  'ovpn': {'ids': ['h3', 'h1', 'h2', 'h4']}},
                         'removed': [{'key': 'wg:' + key('s2'), 'proto': 'wg'}, {'key': 'ovpn:198.51.100.1:443:tcp', 'proto': 'ovpn'}]})
        m['servers'] = [s for s in m['servers'] if s['id'] != 's2']
        m['tunnels'][0]['servers'] = ['s3', 's1']
        m['servers'][0].update(enabled=False, label='мой', country_by='user', country='at')
        m['tunnels'][1]['servers'], m['tunnels'][1]['out'] = ['s4'], ['s5']       # the owner took s5 out of the lane
        m['openvpn'][0]['servers'] = [m['openvpn'][0]['servers'][0]]
        m['openvpn'][0]['out'] = [dict(m['openvpn'][1]['servers'][0])]            # ... and h3 out of the pair
        own0 = rt(m)
        d = self.call('ov_import.compare', m, self.fresh())
        self.assertEqual((d['new'], d['usable'], d['gone']), (2, 2, 0))           # the removed / taken out ones are no news
        m2, _s, added = self.call('ov_import.merge_new', m, SEC, self.fresh(), SEC)
        self.assertEqual(added, ['s7', 'v1:198.51.100.7:1194:udp'])
        self.assertEqual(m2['tunnels'][0]['servers'], ['s3', 's1', 's7'])
        self.assertEqual(m2['tunnels'][1]['servers'], ['s4'])
        new = m2['openvpn'][0]['servers'][-1]
        self.assertEqual((new['id'], new['name'], new['country']), ('h5', 'de1077.nordvpn.com', 'de'))
        self.assertEqual(m2['own']['order']['wg'], {'mode': 'list', 'ids': ['s3', 's2', 's1', 's4', 's5', 's6', 's7']})
        self.assertEqual(m2['own']['order']['ovpn']['ids'], ['h3', 'h1', 'h2', 'h4', 'h5'])
        self.assertEqual(m2['servers'][0], own0['servers'][0])                    # name, country, switch stay
        # again: nothing new
        self.assertEqual(self.call('ov_import.merge_new', m2, SEC, self.fresh(), SEC)[2], [])

    def test_own_servers_are_not_gone(self):
        m = ov_import.upgrade(base())
        m['servers'].append(wg('s9', '203.0.113.9', origin='manual'))
        m['tunnels'][0]['servers'].append('s9')
        m['openvpn'][0]['servers'].append(host('198.51.100.33', id='h9', origin='file'))
        d = self.call('ov_import.compare', m, base())
        self.assertEqual((d['new'], d['gone']), (0, 0))

    def test_known_server_joins_another_line_once(self):
        m = ov_import.upgrade(base())
        f = base()
        f['tunnels'][1].update(servers=['s4', 's5', 's1'], countries=None)
        m['tunnels'][1]['countries'] = None
        m2, _s, added = self.call('ov_import.merge_new', m, SEC, f, SEC)
        self.assertEqual(added, ['s1'])
        self.assertEqual(len(m2['servers']), len(m['servers']))
        self.assertEqual(m2['tunnels'][1]['servers'], ['s4', 's5', 's1'])

    def test_adopt(self):
        e = ov_import.upgrade(base())['openvpn'][0]
        old = base()['openvpn'][0]
        call = lambda a, b, i: self.call('ov_ovprof.adopt', a, b, i)  # noqa: E731
        self.assertEqual(call(old, e, 2), [True, 2, rt(e)])                       # only ids / names came: the process goes on
        re = dict(e, servers=[e['servers'][2], e['servers'][0]], mode='list', pin='h3', out=[e['servers'][1]])
        self.assertEqual(call(e, re, 2), [True, 0, rt(re)])                       # a new order: the index follows the host
        ok, idx, run = call(e, re, 1)                                             # the running host left the list: it stays, marked
        self.assertEqual((ok, idx, run['servers'][2]['host'], run['servers'][2]['away']), (True, 2, '198.51.100.1', True))
        self.assertEqual(call(run, re, 2), [True, 2, run])                        # ... until the change (stable on every tick)
        self.assertEqual(self.call('ov_ovprof.candidates', run, 2, {}, 1), [0, 1])
        self.assertEqual(call(run, re, 0), [True, 0, rt(re)])
        self.assertEqual(call(e, re, None), [True, None, rt(re)])
        self.assertEqual(call(e, dict(e, cipher='AES-256-GCM'), 0), [False, None, None])
        x = rt(e)
        x['servers'][0]['x509'] = 'CN=other.example'                              # the certificate check of the running host changed
        ok, idx, run = call(e, x, 0)
        self.assertEqual((ok, idx), (True, 3))

    def test_switch_helpers(self):
        for rec, want in (({}, True), ({'enabled': True}, True), ({'enabled': False}, False), ({'del': True}, False), (None, False)):
            self.assertEqual(self.call('ov_ovprof.on', rec), want)
        self.assertEqual(self.call('ov_ovprof.host_ok', {'countries': ['de']}, {'country': 'de'}), True)
        self.assertEqual(self.call('ov_ovprof.host_ok', {'countries': ['de']}, {'country': 'nl'}), False)
        self.assertEqual(self.call('ov_ovprof.host_ok', {'countries': []}, {}), True)
        self.assertEqual(self.call('ov_import.host_place', {'x509': 'C=PA, O=NordVPN, CN=nl900.nordvpn.com'}), ['nl900.nordvpn.com', 'nl'])
        self.assertEqual(self.call('ov_import.host_place', {'x509': 'Server One'}), [None, None])

    def test_older_build_reads_the_copy(self):
        """The downgrade promise: the copy keeps the schema number of -80 (an edited copy is never replaced from GL by the version check)."""
        self.assertEqual(ov_import.STORE_SCHEMA, 2)


def edited(**own):
    m = ov_import.upgrade(base())
    m['own'].update(dict({'edits': True}, **own))
    return m


def srv(m, sid):
    return next(s for s in m['servers'] if s['id'] == sid)


class Stage2Walk(Twin):
    """The walk honours the owner's switches, pin, order and mode - and the golden rule stays: every live server of the protocol once,
    then the other protocol."""

    CFG = {'server_order': 'fastest', 'attempts_per_min': 99, 'restart': 'off', 'return_primary': 'never'}

    def walk(self, m, tid='t1', cfg=None, st=None):
        """Every server of the tunnel fails in turn -> the order the walk takes them (walk_pick, marking each failed)."""
        st = dict(st or {})
        order, now = [], 1000
        for _ in range(12):
            to, _fresh, _left = self.pick(m, st, tid, now, cfg)
            if to is None:
                break
            order.append(to)
            st = ov_ctl.after(st, {'do': 'server', 'tunnel': tid, 'server': to}, False, now, dict(self.CFG, **(cfg or {}), block_steps=[1]))
            now += 5
        return order

    def pick(self, m, st, tid, now, cfg):
        c = ov_ctl._cfg(dict(self.CFG, **(cfg or {})))
        s = ov_ctl._st(st)
        return self.call('ov_ctl.walk_pick', m, s, tid, now, c, {}, [], False, True)

    def five(self):
        m = edited()
        m['servers'] += [wg('s7', '203.0.113.7'), wg('s8', '203.0.113.8')]
        m['tunnels'][0]['servers'] += ['s7', 's8']
        return m

    def test_unedited_copy_walks_as_before(self):
        m = base()
        self.assertEqual(self.walk(m), ['s2', 's3'])
        self.assertIs(ov_model.effective(m), m)
        self.assertEqual(self.call('ov_model.leaving', m), [])
        self.assertEqual(self.walk(ov_import.upgrade(m)), ['s2', 's3'])

    def test_off_and_removed_never_taken(self):
        m = self.five()
        srv(m, 's3')['enabled'] = False
        srv(m, 's7')['del'] = True
        self.assertEqual(self.walk(m), ['s2', 's8'])
        sel = self.call('ov_model.select_server', m, 't1', {'now': 1, 'target': 's3'})
        self.assertEqual(sel['code'], C('OWN-SERVER-EXHAUSTED'))

    def test_pin_first_in_both_modes_and_not_after_it_failed(self):
        m = self.five()
        m['own']['order'] = {'wg': {'pin': 's8'}}
        self.assertEqual(self.walk(m), ['s8', 's2', 's3', 's7'])
        m['own']['order']['wg']['mode'] = 'list'
        self.assertEqual(self.walk(m), ['s8', 's2', 's3', 's7'])
        # known silent by the background check = not first (a problem server), still taken after the others - a verdict older than
        # walk_fresh (a12-110 golden3 decision 7); a younger one is known dead: skipped by the walk
        st = {'warm': {'fail': {'s8': 850}, 'last': 850}}
        self.assertEqual(self.walk(m, st=st), ['s2', 's3', 's7', 's8'])
        st = {'warm': {'fail': {'s8': 999}, 'last': 999}}
        self.assertEqual(self.walk(m, st=st), ['s2', 's3', 's7'])
        # the lane path too
        m2 = edited(order={'wg': {'pin': 's5'}})
        m2['servers'].append(wg('s9', '203.0.113.9', 'ua'))
        m2['tunnels'][1]['servers'] = ['s4', 's9', 's5']
        self.assertEqual(self.call('ov_model.select_server', m2, 't2', {'now': 1})['to'], 's5')

    def test_mode_per_protocol_beats_the_common_setting(self):
        m = self.five()
        m['tunnels'][0]['active'] = 's7'
        st = {'rank': {'s2': [1, 0, 9.0], 's3': [1, 0, 1.0], 's8': [1, 0, 5.0], 's1': [1, 0, 3.0]}}
        self.assertEqual(self.walk(m, st=st), ['s3', 's1', 's8', 's2'])                       # fastest (the common setting)
        self.assertEqual(self.walk(m, cfg={'server_order': 'list'}, st=st), ['s8', 's1', 's2', 's3'])  # after the failed one, wrapping
        m['own']['order'] = {'wg': {'mode': 'list'}}
        self.assertEqual(self.walk(m, st=st), ['s8', 's1', 's2', 's3'])
        m['own']['order'] = {'wg': {'mode': 'fastest'}}
        self.assertEqual(self.walk(m, cfg={'server_order': 'list'}, st=st), ['s3', 's1', 's8', 's2'])

    def test_golden_rule_with_the_new_fields(self):
        """The carrier dies; the reserve (OpenVPN) answers: every switched-on WireGuard server once, then - and only then - 034."""
        for mode in ('fastest', 'list'):
            m = self.five()
            m['own']['order'] = {'wg': {'mode': mode, 'pin': 's7'}}
            srv(m, 's3')['enabled'] = False
            st, now, acts = {}, 1000, []
            cfg = dict(self.CFG, bridge='off', pending_wait=11, block_steps=[1800])
            for i in range(40):
                act, st = ov_ctl.decide(m, st, {'t1': False, 'v1': True}, now, cfg, True, {'ovpn_next': {'v1': True}})
                if act['do'] == 'server':
                    acts.append(act['server'])
                    st = ov_ctl.after(st, act, False, now, cfg)
                elif act['do'] == 'switch':
                    acts.append(act['code'] + ' ' + act['tunnel'])
                    break
                now += 1
            self.assertEqual(acts, ['s7', 's2', 's8', C('OWN-CHANNEL-SWITCH') + ' v1'], mode)

    def test_effective(self):
        m = edited()
        for sid in ('s1', 's2', 's3'):
            srv(m, sid)['enabled'] = False
        e = self.call('ov_model.effective', m)
        self.assertEqual(e['channels'][0]['members'], ['t1', 'v1'])       # the carrier stays a member until the channel moved
        m['channels'][0]['active'] = 'v1'
        e = self.call('ov_model.effective', m)
        self.assertEqual(e['channels'][0]['members'], ['v1'])             # then the tunnel without servers leaves the state
        d = ov_model.desired(e)
        self.assertEqual([l['dev'] for l in d['links']], ['ovw2'])
        self.assertIn('ovw1', d['owned'])                                 # the kill switch still names every tunnel of the copy
        m['openvpn'][1]['servers'] = []
        self.assertEqual(self.call('ov_model.effective', m)['channels'][1]['members'], ['t2'])
        m['channels'][1]['enabled'] = False
        e = self.call('ov_model.effective', m)
        self.assertEqual([c['id'] for c in e['channels']], ['c1'])        # an off lane: no route, no mark - the pair carries its traffic
        d = ov_model.desired(e)
        self.assertEqual((d['lanes'], d['links'], [r['prio'] for r in d['rules']]), ([], [], [5200, 5290]))

    def test_must_leave(self):
        m = edited()
        self.assertEqual(self.call('ov_model.leaving', m), [])
        srv(m, 's1')['enabled'] = False
        srv(m, 's4')['del'] = True
        self.assertEqual(self.call('ov_model.leaving', m), ['t1', 't2'])
        m = edited()
        m['tunnels'][0]['servers'], m['tunnels'][0]['out'] = ['s2', 's3'], ['s1']
        self.assertEqual(self.call('ov_model.leaving', m), ['t1'])
        m = edited()
        m['tunnels'][0]['countries'] = ['nl']
        self.assertEqual(self.call('ov_model.leaving', m), ['t1'])
        m = edited()
        m['tunnels'][1]['active'] = 's6'                                  # the lane stands on another country: allowed ...
        self.assertEqual(self.call('ov_model.leaving', m), [])
        m['tunnels'][1]['fallback'] = ['pl']                              # ... but not on this one any more
        self.assertEqual(self.call('ov_model.leaving', m), ['t2'])
        m['tunnels'][1].pop('fallback')
        m['channels'][1]['fallback'] = {'on': False}
        self.assertEqual(self.call('ov_model.leaving', m), ['t2'])

    def test_fallback_countries(self):
        m = edited()
        m['servers'] += [wg('s7', '203.0.113.7', 'pl'), wg('s8', '203.0.113.8', 'ro')]
        m['tunnels'][1]['other'] = ['s6', 's7', 's8']
        b = {'s4': 9, 's5': 9}
        f = {'now': 1, 'blocked': b, 'other_country': True}
        self.assertEqual(self.call('ov_model.select_server', m, 't2', f)['to'], 's6')
        m['tunnels'][1]['fallback'] = ['ro', 'pl']
        self.assertEqual(self.call('ov_model.select_server', m, 't2', f)['to'], 's8')
        b['s8'] = 9
        self.assertEqual(self.call('ov_model.select_server', m, 't2', f)['to'], 's7')
        b['s7'] = 9
        self.assertEqual(self.call('ov_model.select_server', m, 't2', f)['code'], C('OWN-SERVER-EXHAUSTED'))

    def leave(self, m, st, probes, gone, now=1000, cfg=None, lcfg=None, facts=None, wan=True):
        c = dict(self.CFG, **(cfg or {}))
        return self.call('ov_ctl.decide_leave', ov_model.effective(m), ov_ctl._st(st), probes, now, c, lcfg or {}, wan, facts or {}, gone)

    def test_leave_the_carrier(self):
        m = self.five()
        srv(m, 's1')['enabled'] = False
        srv(m, 's3')['enabled'] = False
        st, acts, now = {}, [], 1000
        pr = {'t1': True, 'v1': True}
        for _ in range(6):
            act, st = self.leave(m, st, pr, ['t1'], now, {'block_steps': [1800]})
            acts.append((act['do'], act.get('server') or act.get('tunnel'), act.get('wait')))
            if act['do'] != 'server':
                break
            st = ov_ctl.after(st, act, False, now, dict(self.CFG, block_steps=[1800]))  # the handshake failed: the traffic stayed
            self.assertIsNone(st['check'])                                              # no account check: nothing is down
            now += 1
        self.assertEqual(acts, [('server', 's2', True), ('server', 's7', True), ('server', 's8', True), ('switch', 'v1', None)])
        self.assertEqual((act['code'], act['channel'], act['from']), (C('OWN-CHANNEL-SWITCH'), 'c1', 't1'))
        # the other member does not answer: the traffic stays where it is (never cut)
        self.assertEqual(self.leave(m, st, {'t1': True, 'v1': False}, ['t1'], now)[0]['do'], 'none')
        # nothing during a WAN outage, a late tick, a bridge, an attempt in flight
        self.assertEqual(self.leave(m, {}, pr, ['t1'], wan=False)[0]['do'], 'none')
        self.assertEqual(self.leave(m, {}, pr, ['t1'], facts={'late': True})[0]['do'], 'none')
        self.assertEqual(self.leave(m, {'bridge': {'from': 'v1', 'since': 1}}, pr, ['t1'])[0]['do'], 'none')
        self.assertEqual(self.leave(m, {'pending': {'t1': ['server', 's2', 999]}}, pr, ['t1'])[0]['do'], 'none')

    def test_leave_a_reserve_at_once(self):
        m = self.five()
        m['channels'][0]['active'] = 'v1'
        srv(m, 's1')['del'] = True
        act, _st = self.leave(m, {}, {'t1': True, 'v1': True}, ['t1'])
        self.assertEqual((act['do'], act['server'], act['wait'], act['async']), ('server', 's2', False, True))
        # every one failed a minute ago: the longest failed one, never the removed one
        st = {'failed_at': {'t1': {'s2': 900, 's3': 800, 's7': 850, 's8': 870}}}
        self.assertEqual(self.leave(m, st, {'t1': True}, ['t1'])[0]['server'], 's3')

    def test_leave_is_paced_by_the_account_guards(self):
        m = self.five()
        srv(m, 's1')['enabled'] = False
        act, _s = self.leave(m, {'att': [990, 991, 992, 993]}, {'t1': True, 'v1': True}, ['t1'], cfg={'attempts_per_min': 4})
        self.assertEqual((act['do'], act['notes'][0]['rule']), ('none', 'storm'))

    def test_leave_openvpn_host(self):
        m = edited()
        m['channels'][0]['active'] = 'v1'
        pr, nx = {'t1': True, 'v1': True}, {'ovpn_next': {'v1': True}}
        act, _s = self.leave(m, {}, pr, ['v1'], facts=nx)                              # the bridge off: the executor changes the host itself
        self.assertEqual((act['do'], act['tunnel'], act.get('server')), ('server', 'v1', None))
        # the bridge on: first the LAN through WireGuard, then the host behind it, then back after 10 s of answers of the NEW host
        act, st = self.leave(m, {}, pr, ['v1'], facts=nx, cfg={'bridge': 'on'})
        self.assertEqual((act['do'], act['code'], act['tunnel'], act['bridge']), ('switch', C('OWN-BRIDGE'), 't1', 'start'))
        st = ov_ctl.after(st, act, True, 1000, dict(self.CFG, bridge='on'))
        self.assertEqual(st['bridge'], {'from': 'v1', 'since': 1000})
        m['channels'][0]['active'] = 't1'
        st['stats']['v1'] = {'ring': '1', 'rtt': None, 'ok_since': 900}
        act, st = self.leave(m, st, pr, ['v1', 't2'], 1001, facts=nx, cfg={'bridge': 'on'})
        self.assertEqual((act['do'], act['tunnel'], act['wait'], st['stats']['v1']['ok_since']), ('server', 'v1', False, None))
        cfg = dict(self.CFG, bridge='on', bridge_confirm=10)  # a12-82: the -80 confirmation (default 60 s: test_ov_bridge82)
        back = None
        for now in range(1003, 1030):
            act, st = ov_ctl.decide(m, st, {'t1': True, 'v1': True, 't2': True, 'v2': True}, now, cfg, True, nx)
            if act['do'] != 'none':
                back = (now, act['do'], act['tunnel'], act['bridge'])
                break
        self.assertEqual(back, (1013, 'switch', 'v1', 'back'))
        m['channels'][0]['active'] = 'v1'
        act, _s = self.leave(m, {}, {'t1': False, 'v1': True}, ['v1'], facts=nx, cfg={'bridge': 'on'})
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v1'))                 # nobody to bridge through: the change itself
        act, _s = self.leave(m, {}, {'t1': True, 'v1': True}, ['v1'], facts={'ovpn_next': {'v1': False}})
        self.assertEqual((act['do'], act['tunnel'], act['from']), ('switch', 't1', 'v1'))

    def test_lane_other_protocol_only_when_allowed_or_empty(self):
        m = edited()
        srv(m, 's4')['enabled'] = False
        st = {'failed_at': {'t2': {'s5': 990}}}
        pr = {'t1': True, 'v1': True, 't2': True, 'v2': True}
        self.assertEqual(self.leave(m, st, pr, ['t2'])[0]['do'], 'none')               # s5 exists, only failed now: the lane waits
        lc = {'dst_net676': {'other_protocol': True}}
        self.assertEqual(self.leave(m, st, pr, ['t2'], lcfg=lc)[0]['tunnel'], 'v2')
        act = self.leave(m, st, pr, ['t2'], lcfg={'dst_net676': {'other_country': True, 'character': 'normal'}})[0]
        self.assertEqual((act['do'], act['server'], act['code'], act['wait']), ('server', 's6', C('OWN-LANE-OTHER-COUNTRY'), True))
        act = self.leave(m, st, pr, ['t2'], lcfg={'dst_net676': {'other_country': True, 'character': 'stable'}})[0]
        self.assertEqual(act['do'], 'none')                                            # the strict lane never leaves its country
        srv(m, 's5')['enabled'] = False
        srv(m, 's6')['enabled'] = False
        act = self.leave(m, st, pr, ['t2'])[0]                                         # no server left at all: the other protocol
        self.assertEqual((act['do'], act['tunnel'], act['lane']), ('switch', 'v2', True))

    def test_lane_never_goes_home_onto_a_switched_off_server(self):
        """a12-89 (stand -88 lanes_ops83 o6, 04:10-04:15): the owner switched off s18 under lane c2 while every other server of its WireGuard
        member was blocked by an earlier failure: the lane left to its OpenVPN member at once (VPN-OWN-034 leave=true, right) - and its
        return to the first member (VPN-OWN-075) brought it back onto the switched-off s18 every ~120 s, three times in 300 s. A member
        standing on a server the owner took away is never a return target; it comes home after its own normal change."""
        m = edited()
        srv(m, 's4')['enabled'] = False
        lc = {'dst_net676': {'other_protocol': True, 'return_after': 120}}
        pr = {'t1': True, 'v1': True, 't2': True, 'v2': True}
        st = {'blocked': {'s5': 9999}, 'strikes': {'s5': [1, 900]}}
        act, st = self.leave(m, st, pr, ['t2'], lcfg=lc)                               # s5 blocked: nothing of WireGuard left
        self.assertEqual((act['do'], act['tunnel'], act['lane'], act['from']), ('switch', 'v2', True, 't2'))
        m['channels'][1]['active'] = 'v2'                                              # the switch committed
        nx = {'ovpn_next': {'v1': True, 'v2': True}}
        st['stats'] = {'t2': {'ring': '1' * 20, 'rtt': 30, 'ok_since': 1000}, 'v2': {'ring': '1' * 20, 'rtt': 40, 'ok_since': 1000}}
        c = ov_ctl._cfg(dict(self.CFG))

        def lanes(model, facts, now=1200):
            return self.call('ov_ctl.decide_lanes', ov_model.effective(model), ov_ctl._st(st), pr, now, c, lc, True, facts)[0]
        self.assertEqual(lanes(m, nx)['do'], 'none')                                   # t2 still stands on s4 (off): it stays away
        self.assertEqual(lanes(m, dict(nx, gone=['t2']))['do'], 'none')                # the executor's word alone is enough too
        # the reserve itself: no server to change to while s5 is blocked; once the block is over - its normal change (async)
        act = self.leave(m, st, pr, ['t2'], lcfg=lc)[0]
        # Fable -88 F88-01: never silent - VPN-OWN-013 (no other allowed server now), retried when the block ends
        self.assertEqual((act['do'], act['notes']), ('none', [{'code': C('OWN-SERVER-EXHAUSTED'), 'tunnel': 't2', 'retry_at': 9999}]))
        act = self.leave(m, dict(st, blocked={}), pr, ['t2'], lcfg=lc)[0]
        self.assertEqual((act['do'], act['tunnel'], act['server'], act['wait']), ('server', 't2', 's5', False))
        srv(m, 's4')['enabled'] = True                                                 # the owner switched it on again: home as before
        act = lanes(m, nx)
        self.assertEqual((act['do'], act['code'], act['tunnel'], act['from']), ('switch', C('OWN-LANE-HOME'), 't2', 'v2'))
        self.assertEqual(lanes(m, dict(nx, gone=['t2']))['do'], 'none')                # an OpenVPN-style word of the executor holds it

    def test_pair_never_returns_onto_a_switched_off_primary(self):
        """a12-89: the pair's return to its primary (return_primary always) and the way back from a bridge never go onto a member that
        stands on a server the owner took away; an emergency (the carrier dead) still may."""
        m = edited()
        m['channels'][0]['active'] = 'v1'
        srv(m, 's1')['enabled'] = False
        pr = {'t1': True, 'v1': True, 't2': True, 'v2': True}
        nx = {'ovpn_next': {'v1': True, 'v2': True}}
        c = ov_ctl._cfg(dict(self.CFG, return_primary='always', return_after=60))
        st = {'stats': {'t1': {'ring': '1' * 20, 'rtt': 30, 'ok_since': 1000}, 'v1': {'ring': '1' * 20, 'rtt': 40, 'ok_since': 1000}}}

        def dec(model, facts, st0=None, now=1200, probes=None):
            return self.call('ov_ctl.decide', ov_model.effective(model), ov_ctl._st(st0 or st), probes or pr, now, c, True, facts)[0]
        self.assertNotEqual(dec(m, nx)['code'], C('OWN-RETURN-PRIMARY'))
        self.assertEqual(dec(m, nx)['do'], 'none')
        srv(m, 's1')['enabled'] = True
        act = dec(m, nx)
        self.assertEqual((act['do'], act['code'], act['tunnel']), ('switch', C('OWN-RETURN-PRIMARY'), 't1'))
        self.assertEqual(dec(m, dict(nx, gone=['t1']))['do'], 'none')
        # the way back from a bridge to the walked OpenVPN member whose host the owner switched off: it waits for the host change
        m['channels'][0]['active'] = 't1'
        sb = {'bridge': {'from': 'v1', 'since': 1000}, 'stats': st['stats']}
        act = dec(m, nx, sb)
        self.assertEqual((act['do'], act['tunnel'], act.get('bridge')), ('switch', 'v1', 'back'))
        self.assertEqual(dec(m, dict(nx, gone=['v1']), sb)['do'], 'none')

    def test_leave_never_moves_onto_a_leaving_member(self):
        """a12-89: the leave after an edit never moves the channel onto a member that has to leave itself."""
        m = edited()
        srv(m, 's4')['enabled'] = False
        srv(m, 's5')['enabled'] = False
        srv(m, 's6')['enabled'] = False
        pr = {'t1': True, 'v1': True, 't2': True, 'v2': True}
        act = self.leave(m, {}, pr, ['t2'])[0]
        self.assertEqual((act['do'], act['tunnel']), ('switch', 'v2'))
        self.assertEqual(self.leave(m, {}, pr, ['t2', 'v2'])[0]['do'], 'none')         # v2's host is off too: the traffic stays

    def test_leave_never_bridges_onto_a_leaving_member(self):
        """a12-91 (Nano n89laneoff X1): the OpenVPN carrier's host was switched off and the bridge is on - the LAN never goes over a
        pair member that stands on a server the owner switched off itself; then the host changes without the bridge (the change itself)."""
        m = edited()
        m['channels'][0]['active'] = 'v1'
        pr, nx, cfg = {'t1': True, 'v1': True}, {'ovpn_next': {'v1': True}}, {'bridge': 'on'}
        act = self.leave(m, {}, pr, ['v1'], facts=nx, cfg=cfg)
        self.assertEqual((act[0]['do'], act[0]['code'], act[0]['tunnel']), ('switch', C('OWN-BRIDGE'), 't1'))
        srv(m, 's1')['enabled'] = False                                                # t1 stands on a switched-off server too
        act = self.leave(m, {}, pr, ['v1', 't1'], facts=nx, cfg=cfg)[0]
        self.assertEqual((act['do'], act['tunnel'], act.get('server')), ('server', 'v1', None))
        act = self.leave(m, {}, pr, ['v1'], facts=nx, cfg=cfg)[0]                      # the model alone says it, too
        self.assertEqual((act['do'], act['tunnel']), ('server', 'v1'))

    def test_openvpn_candidates(self):
        e = ov_import.upgrade(base())['openvpn'][0]
        e['servers'] += [host('198.51.100.3', id='h9', country='nl'), host('198.51.100.4', id='h10', country='de')]
        call = lambda en, cur, st=None: self.call('ov_ovprof.candidates', en, cur, st or {}, 1000)  # noqa: E731
        self.assertEqual(call(e, 0), [2, 3, 4, 1])                                     # R18: other hosts, then the other port
        self.assertEqual(call(dict(e, mode='list'), 2), [3, 4, 0, 1])                  # the owner's order after the failed one, wrapping
        self.assertEqual(call(dict(e, mode='list'), None), [0, 1, 2, 3, 4])
        self.assertEqual(call(dict(e, pin='h10'), 0), [4, 2, 3, 1])
        self.assertEqual(call(dict(e, pin='h10', mode='list'), 2), [4, 3, 0, 1])
        e2 = rt(e)
        e2['servers'][2]['enabled'] = False
        e2['servers'][1]['del'] = True
        self.assertEqual(call(e2, 0), [3, 4])
        self.assertEqual(call(dict(e2, countries=['de']), 0), [4])
        tried = {'soft': {'198.51.100.4': [1, 990]}}
        self.assertEqual(call(dict(e, pin='h10'), 0, tried), [2, 3, 1, 4])             # a pinned host that failed is not first
        got = self.call('ov_ovprof.pick', e2, 0, {}, 1000, None, None)
        self.assertEqual(got[0], 3)
        e3 = rt(e2)
        for s in e3['servers']:
            s['enabled'] = False
        self.assertEqual(self.call('ov_ovprof.pick', e3, 0, {}, 1000, None, None)[:2], [None, C('OWN-OVPN-NO-CANDIDATE')])

    def test_purge(self):
        m = edited(order={'wg': {'ids': ['s1', 's2', 's3'], 'pin': 's2'}, 'ovpn': {'ids': ['h1', 'h2'], 'pin': 'h3'}})
        for e in m['openvpn']:
            for s in e['servers']:
                if s['id'] == 'h3':
                    s['del'] = True
        m['openvpn'][0]['pin'] = 'h3'
        srv(m, 's1')['del'] = True
        srv(m, 's2')['del'] = True
        self.assertTrue(self.call('ov_servers.purgeable', m, ['h3']))
        sec = dict(SEC, **{'psk:s2': 'x'})
        m2, sec2, gone, ch = self.call('ov_servers.purge', m, sec, ['h3'])
        self.assertEqual((gone, ch, 'psk:s2' in sec2), (['s2'], True, False))          # s1 still carries, a process stands on h3
        self.assertEqual(m2['tunnels'][0]['servers'], ['s1', 's3'])
        self.assertNotIn('pin', m2['own']['order']['wg'])
        self.assertEqual(m2['own']['order']['wg']['ids'], ['s1', 's3'])
        m3, _s, gone, ch = self.call('ov_servers.purge', m2, sec2, [])
        self.assertEqual((gone, ch), (['h3'], False))
        self.assertEqual([[s['id'] for s in e['servers']] for e in m3['openvpn']], [['h1', 'h2'], ['h4']])
        self.assertNotIn('pin', m3['openvpn'][0])
        self.assertFalse(self.call('ov_servers.purgeable', m3, []))


PRIV2, PUB2, PSK2 = 'M' * 42 + 'A=', 'N' * 42 + 'A=', 'O' * 42 + 'A='
CTX_ON = {'mode': 'on', 'busy': {'v1': ['h1']}, 'stable': [], 'foreign': {'dst_net676': True}, 'resolved': {'de77.example.net': '203.0.113.77'}}
CTX_OFF = dict(CTX_ON, mode='off', busy={})


class Stage3Edit(Twin):
    """One batch of the page: every operation, every refusal, all or nothing, nothing under a tunnel is cut."""

    def ed(self, m, ops, ctx=None, sec=None):
        r = self.call('ov_servers.edit', m, dict(SEC, **(sec or {})), ops, CTX_ON if ctx is None else ctx, raw=True)
        if not r['ok']:
            self.assertNotIn('model', r)
            self.assertEqual((r['results'], r['notes']), ([], []))
        return r

    def why(self, m, op, ctx=None):
        r = self.ed(m, [op], ctx)
        self.assertEqual(r['why'], 'ops', op)
        e = r['errors'][0]
        return e['field'], e['why'], e['code']

    def test_order_mode_pin(self):
        r = self.ed(base(), [{'op': 'order', 'proto': 'wg', 'ids': ['s3', 's1', 's5', 's4']}, {'op': 'mode', 'proto': 'wg', 'mode': 'list'},
                             {'op': 'pin', 'proto': 'ovpn', 'server': 'h4'}, {'op': 'order', 'proto': 'ovpn', 'ids': ['h3', 'h2']},
                             {'op': 'mode', 'proto': 'ovpn', 'mode': 'list'}])
        self.assertTrue(r['ok'], r)
        m = r['model']
        self.assertEqual(m['own']['order']['wg']['ids'], ['s3', 's1', 's5', 's4', 's2', 's6'])
        self.assertEqual([x['servers'] for x in m['tunnels']], [['s3', 's1', 's2'], ['s5', 's4']])  # one order per protocol, every line
        self.assertEqual([[s['id'] for s in e['servers']] for e in m['openvpn']], [['h3', 'h2', 'h1'], ['h3', 'h4']])
        self.assertEqual([(e['mode'], e['pin']) for e in m['openvpn']], [('list', 'h4')] * 2)
        self.assertEqual(m['own']['edits'], True)
        self.assertEqual([x['code'] for x in r['results']], [C('OWN-EDIT-ORDER')] * 5)
        self.assertEqual(r['leaving'], [])                             # an order never moves the traffic
        self.assertEqual([x['active'] for x in m['tunnels']], ['s1', 's4'])
        r = self.ed(m, [{'op': 'pin', 'proto': 'ovpn', 'server': None}])
        self.assertNotIn('pin', r['model']['openvpn'][0])
        self.assertEqual(self.why(m, {'op': 'order', 'proto': 'wg', 'ids': ['s1', 's1']}), ('ids', 'form', C('OWN-EDIT-REFUSED')))
        self.assertEqual(self.why(m, {'op': 'order', 'proto': 'wg', 'ids': ['h1']})[1], 'unknown')
        self.assertEqual(self.why(m, {'op': 'pin', 'proto': 'wg', 'server': 'h1'})[1], 'unknown')
        self.assertEqual(self.why(m, {'op': 'mode', 'proto': 'wg', 'mode': 'x'})[:2], ('mode', 'form'))

    def test_enable_remove_under_the_traffic(self):
        r = self.ed(base(), [{'op': 'enable', 'server': 's1', 'on': False}, {'op': 'remove', 'server': 's2'}, {'op': 'enable', 'server': 'h1', 'on': False},
                             {'op': 'remove', 'server': 'h2'}])
        m = r['model']
        self.assertEqual(r['leaving'], ['h1', 's1'])
        self.assertEqual([x['code'] for x in r['results']], [C('OWN-EDIT-LEAVING'), C('OWN-EDIT-REMOVED'), C('OWN-EDIT-LEAVING'), C('OWN-EDIT-REMOVED')])
        self.assertEqual(m['tunnels'][0]['active'], 's1')              # the traffic stays until the normal change
        self.assertEqual([x['key'] for x in m['own']['removed']], ['wg:' + key('s2'), 'ovpn:198.51.100.1:443:tcp'])
        self.assertEqual((srv(m, 's2')['del'], srv(m, 's2')['usable']), (True, False))
        # removed while it carries: a ghost in the copy until the daemon purges it
        r = self.ed(base(), [{'op': 'remove', 'server': 's1'}])
        self.assertEqual((r['leaving'], r['results'][0]['code']), (['s1'], C('OWN-EDIT-LEAVING')))
        # back on = no longer leaving
        self.assertEqual(self.ed(m, [{'op': 'enable', 'server': 's1', 'on': True}])['leaving'], ['h1'])
        self.assertEqual(self.why(m, {'op': 'enable', 'server': 's2', 'on': True})[1], 'unknown')  # a removed one is gone for the page
        r = self.ed(m, [{'op': 'restore', 'key': 'wg:' + key('s2')}])
        self.assertEqual([x['key'] for x in r['model']['own']['removed']], ['ovpn:198.51.100.1:443:tcp'])
        self.assertEqual(self.why(m, {'op': 'restore', 'key': 'wg:x'})[1], 'unknown')

    def test_mode_off_settles_at_once(self):
        r = self.ed(base(), [{'op': 'remove', 'server': 's1'}, {'op': 'pin', 'proto': 'wg', 'server': 's3'}], CTX_OFF, {'psk:s1': 'x'})
        m = r['model']
        self.assertEqual((r['leaving'], m['tunnels'][0]['active'], [s['id'] for s in m['servers']]), ([], 's3', ['s2', 's3', 's4', 's5', 's6']))
        self.assertNotIn('psk:s1', r['secrets'])

    def test_a_line_never_loses_its_last_server(self):
        all_wg = [{'op': 'enable', 'server': s, 'on': False} for s in ('s1', 's2', 's3')]
        r = self.ed(base(), all_wg)                                     # the pair goes on through OpenVPN
        self.assertTrue(r['ok'])
        self.assertEqual(r['leaving'], ['s1'])
        ov = [{'op': 'enable', 'server': s, 'on': False} for s in ('h1', 'h2', 'h3')]
        r = self.ed(base(), all_wg + ov)
        self.assertEqual([(e['why'], e['line'], e['i'], e['code']) for e in r['errors']], [('empty_line', 'c1', 5, C('OWN-EDIT-EMPTY-LINE'))])
        # the same batch with a new server on is fine (the result counts, not the steps)
        self.assertTrue(self.ed(base(), all_wg + ov + [{'op': 'enable', 'server': 's2', 'on': True}])['ok'])
        # a lane that may use another country still has s6; without it - refused
        lane = [{'op': 'enable', 'server': s, 'on': False} for s in ('s4', 's5', 'h3', 'h4')]
        self.assertTrue(self.ed(base(), lane)['ok'])
        self.assertEqual(self.ed(base(), lane, dict(CTX_ON, foreign={'dst_net676': False}))['errors'][0]['line'], 'c2')
        self.assertEqual(self.ed(base(), lane, dict(CTX_ON, stable=['dst_net676']))['errors'][0]['line'], 'c2')
        self.assertTrue(self.ed(base(), lane + [{'op': 'lane', 'line': 'c2', 'on': False}], dict(CTX_ON, stable=['dst_net676']))['ok'])

    def test_a_sleeping_tunnel_wakes_on_a_switched_on_server(self):
        m = self.ed(base(), [{'op': 'enable', 'server': s, 'on': False} for s in ('s1', 's2', 's3')])['model']
        m['channels'][0]['active'] = 'v1'                               # the controller moved the pair (034); t1 left the state
        r = self.ed(m, [{'op': 'enable', 'server': 's3', 'on': True}])
        self.assertEqual((r['leaving'], r['model']['tunnels'][0]['active']), ([], 's3'))

    def test_edit_fields(self):
        m = base()
        r = self.ed(m, [{'op': 'edit', 'server': 's1', 'name': ' Франкфурт ', 'country': 'AT'}, {'op': 'edit', 'server': 'h3', 'name': 'мост', 'country': 'nl'}])
        m1 = r['model']
        s = srv(m1, 's1')
        self.assertEqual((s['label'], s['country'], s['country_by'], s['country_gl']), ('Франкфурт', 'at', 'user', 'de'))
        self.assertEqual(m1['tunnels'][0]['other'], ['s1'])             # outside the countries of the line now: kept, not walked
        self.assertEqual(r['leaving'], ['s1'])
        self.assertEqual([x['label'] for e in m1['openvpn'] for x in e['servers'] if x['id'] == 'h3'], ['мост', 'мост'])
        r = self.ed(m1, [{'op': 'edit', 'server': 's1', 'name': None, 'country': None}])
        s = srv(r['model'], 's1')
        self.assertEqual((s.get('label'), s['country'], s.get('country_by'), r['leaving']), (None, 'de', None, []))
        # address / key: only of a server nothing stands on
        self.assertEqual(self.why(m, {'op': 'edit', 'server': 's1', 'port': 1}), ('port', 'carrying', C('OWN-EDIT-REFUSED')))
        self.assertEqual(self.why(m, {'op': 'edit', 'server': 'h1', 'host': '198.51.100.8'})[1], 'carrying')
        r = self.ed(m, [{'op': 'edit', 'server': 's2', 'host': 'de77.example.net', 'port': 443, 'pub': PUB2, 'psk': PSK2}])
        s = srv(r['model'], 's2')
        self.assertEqual((s['host'], s['host_name'], s['port'], s['pub'], s['psk']), ('203.0.113.77', 'de77.example.net', 443, PUB2, True))
        self.assertEqual(r['secrets']['psk:s2'], PSK2)
        self.assertEqual(r['notes'], [{'i': 0, 'code': C('OWN-EDIT-RESOLVED'), 'host_name': 'de77.example.net', 'host': '203.0.113.77'}])
        self.assertEqual([x['key'] for x in r['model']['own']['removed']], ['wg:' + key('s2')])  # GL's version does not come back beside it
        r = self.ed(r['model'], [{'op': 'edit', 'server': 's2', 'psk': ''}], sec={'psk:s2': PSK2})
        self.assertEqual((srv(r['model'], 's2')['psk'], 'psk:s2' in r['secrets']), (False, False))
        r = self.ed(m, [{'op': 'edit', 'server': 'h2', 'host': '198.51.100.44', 'transport': 'udp', 'port': 1195, 'x509': 'CN=de9.nordvpn.com'}])
        h = r['model']['openvpn'][0]['servers'][1]
        self.assertEqual((h['host'], h['port'], h['proto'], h['x509'], h['id']), ('198.51.100.44', 1195, 'udp', 'CN=de9.nordvpn.com', 'h2'))
        for op, want in (({'name': 'a' * 65}, ('name', 'name')), ({'name': 'a\nb'}, ('name', 'name')), ({'country': 'deu'}, ('country', 'country')),
                         ({'host': '127.0.0.1'}, ('host', 'host')), ({'host': 'nope.example'}, ('host', 'resolve')),
                         ({'host': 'berlin.de.wg.nordhold.net'}, ('host', 'pool')), ({'port': 0}, ('port', 'port')), ({'port': '1'}, ('port', 'port')),
                         ({'pub': 'x'}, ('pub', 'key')), ({'psk': 'x'}, ('psk', 'psk')), ({'transport': 'udp'}, ('transport', 'form')),
                         ({'host': '203.0.113.3', 'pub': key('s3')}, ('host', 'dup'))):
            self.assertEqual(self.why(m, dict(op, op='edit', server='s2'))[:2], want, op)
        self.assertEqual(self.why(m, {'op': 'edit', 'server': 'h2', 'host': '198.51.100.2', 'port': 1194, 'transport': 'udp',
                                      'x509': 'CN=x.example'})[1], 'dup')
        self.assertEqual(self.why(m, {'op': 'edit', 'server': 'h2', 'host': '198.51.100.45'})[:2], ('x509', 'x509'))

    def test_add_wireguard(self):
        op = {'op': 'add', 'proto': 'wg', 'name': 'Мой', 'host': 'de77.example.net', 'port': 51820, 'pub': PUB2, 'psk': PSK2, 'country': 'de',
              'account': 'i1', 'lines': ['t1', 't2'], 'place': 'last', 'ref': 'new1'}
        r = self.ed(base(), [op, {'op': 'pin', 'proto': 'wg', 'server': 'new1'}])
        m = r['model']
        s = srv(m, 's7')
        self.assertEqual((s['host'], s['label'], s['origin'], s['identity'], s['country_by'], s['usable']), ('203.0.113.77', 'Мой', 'manual', 'i1', 'user', True))
        self.assertEqual((m['tunnels'][0]['servers'][-1], m['tunnels'][1]['other']), ('s7', ['s6', 's7']))  # the lane: kept, another country
        self.assertEqual((r['secrets']['psk:s7'], m['own']['order']['wg']['pin'], r['leaving']), (PSK2, 's7', []))
        self.assertNotIn(PSK2, json.dumps(m))
        self.assertEqual(r['results'][0], {'i': 0, 'code': C('OWN-EDIT-ADDED'), 'id': 's7'})
        # a new account: its private key only in the secrets; the same key again = the same account
        acc = {'private_key': PRIV2, 'address': ['10.9.0.2/32']}
        r = self.ed(base(), [dict(op, host='203.0.113.90', account=acc, lines=[], place='first', ref='a'),
                             dict(op, host='203.0.113.91', account=dict(acc, mtu=1400), lines=['t1'], ref='b')])
        m = r['model']
        self.assertEqual([i['id'] for i in m['identities']], ['i1', 'i2'])
        self.assertEqual((srv(m, 's7')['identity'], srv(m, 's8')['identity'], r['secrets']['key:i2']), ('i2', 'i2', PRIV2))
        self.assertNotIn(PRIV2, json.dumps(m))
        self.assertEqual(m['own']['order']['wg']['ids'][0], 's7')
        for ch, want in (({'pub': 'bad'}, ('pub', 'key', C('OWN-EDIT-KEY-BAD'))), ({'psk': 'bad'}, ('psk', 'psk', C('OWN-EDIT-KEY-BAD'))),
                         ({'account': 'i9'}, ('account', 'account', C('OWN-UNKNOWN-ID'))), ({'account': None}, ('account', 'account', C('OWN-EDIT-REFUSED'))),
                         ({'account': {'private_key': 'x'}}, ('account', 'key', C('OWN-EDIT-KEY-BAD'))),
                         ({'account': {'private_key': PUB2, 'address': ['10.9.0.2/32']}}, ('account', 'key', C('OWN-EDIT-KEY-BAD'))),
                         ({'account': {'private_key': PRIV2, 'address': ['x']}}, ('account', 'address', C('OWN-EDIT-REFUSED'))),
                         ({'account': {'private_key': SEC['key:i1'], 'address': ['10.9.9.9/32']}}, ('account', 'address', C('OWN-EDIT-REFUSED'))),
                         ({'lines': ['v1']}, ('lines', 'unknown', C('OWN-UNKNOWN-ID'))), ({'lines': 't1'}, ('lines', 'lines', C('OWN-EDIT-REFUSED'))),
                         ({'place': 'x'}, ('place', 'form', C('OWN-EDIT-REFUSED'))), ({'proto': 'x'}, ('proto', 'form', C('OWN-EDIT-REFUSED'))),
                         ({'host': '203.0.113.1', 'pub': key('s1')}, ('host', 'dup', C('OWN-EDIT-DUP'))), ({'from': {'token': 'x', 'n': 0}}, ('from', 'token', C('OWN-EDIT-REFUSED')))):
            self.assertEqual(self.why(base(), dict(op, **ch)), want, ch)
        # the limit of a line is a refusal, never a silent cut
        m = base()
        m['servers'] += [wg('s%d' % i, '203.0.113.%d' % i) for i in range(100, 129)]
        m['tunnels'][0]['servers'] += ['s%d' % i for i in range(100, 129)]
        self.assertEqual(self.why(m, dict(op, lines=['t1'])), ('lines', 'limit', C('OWN-LIMIT')))

    def test_add_openvpn(self):
        op = {'op': 'add', 'proto': 'ovpn', 'host': 'de77.nordvpn.com', 'port': 1194, 'transport': 'udp', 'profile': 'v1', 'lines': ['v1', 'v2']}
        ctx = dict(CTX_ON, resolved={'de77.nordvpn.com': '198.51.100.77'})
        r = self.ed(base(), [op], ctx)
        self.assertTrue(r['ok'], r)
        a, b = (e['servers'][-1] for e in r['model']['openvpn'])
        self.assertEqual(a, b)
        self.assertEqual((a['id'], a['x509'], a['country'], a['name'], a['origin'], a['host_name']),
                         ('h5', 'CN=de77.nordvpn.com', 'de', 'de77.nordvpn.com', 'manual', 'de77.nordvpn.com'))
        r = self.ed(base(), [dict(op, lines=[])], ctx)                  # «не в линии»: known, not walked
        self.assertEqual([s['id'] for s in r['model']['openvpn'][0]['out']], ['h5'])
        self.assertEqual(self.why(base(), dict(op, host='198.51.100.78')), ('x509', 'x509', C('OWN-EDIT-REFUSED')))  # never a weaker check
        self.assertTrue(self.ed(base(), [dict(op, host='198.51.100.78', x509='CN=de78.nordvpn.com')])['ok'])
        self.assertEqual(self.why(base(), dict(op, host='198.51.100.1', x509='CN=a.example'))[1], 'dup')
        self.assertEqual(self.why(base(), dict(op, profile='v9'), ctx)[:2], ('profile', 'profile'))
        self.assertEqual(self.why(base(), dict(op, transport='x'), ctx)[:2], ('transport', 'form'))
        self.assertEqual(self.why(base(), dict(op, lines=['t1']), ctx)[:2], ('lines', 'unknown'))
        m = base()
        m['openvpn'][1]['cipher'] = 'AES-128-CBC'                       # another profile: its hosts are never mixed in
        self.assertEqual(self.why(m, op, ctx)[:2], ('lines', 'profile'))

    def test_lines(self):
        r = self.ed(base(), [{'op': 'members', 'tunnel': 't1', 'servers': ['s2', 's3', 's6']}, {'op': 'members', 'tunnel': 'v1', 'servers': ['h3', 'h4']},
                             {'op': 'countries', 'tunnel': 't2', 'countries': ['nl', 'ua']}, {'op': 'fallback', 'line': 'c2', 'on': True, 'countries': ['ro', 'de']},
                             {'op': 'other_protocol', 'line': 'c2', 'on': True}, {'op': 'lane_name', 'line': 'c2', 'name': 'YouTube'},
                             {'op': 'primary', 'line': 'c1', 'tunnel': 'v1'}, {'op': 'lane_order', 'lines': ['c2']}])
        self.assertTrue(r['ok'], r)
        m = r['model']
        t1, t2 = m['tunnels']
        self.assertEqual((t1['servers'], t1['other'], t1['out']), (['s2', 's3'], ['s6'], ['s1']))
        self.assertEqual((t2['servers'], t2.get('other'), t2['fallback']), (['s4', 's5', 's6'], None, ['ro', 'de']))
        v1 = m['openvpn'][0]
        self.assertEqual(([s['id'] for s in v1['servers']], [s['id'] for s in v1['out']]), (['h3', 'h4'], ['h1', 'h2']))
        self.assertEqual(r['leaving'], ['h1', 's1'])
        c1, c2 = m['channels']
        self.assertEqual((c2['fallback'], c2['other_protocol'], c2['label'], c1['primary'], c1['active']), ({'on': True}, True, 'YouTube', 'v1', 't1'))
        self.assertEqual(r['results'][4]['id'], 'c2')
        # back in: the same record, the same id
        r = self.ed(m, [{'op': 'members', 'tunnel': 't1', 'servers': ['s1', 's2', 's3']}, {'op': 'members', 'tunnel': 'v1', 'servers': ['h1', 'h3']}])
        self.assertEqual((r['leaving'], r['model']['tunnels'][0].get('out')), ([], ['s6']))
        r = self.ed(m, [{'op': 'countries', 'tunnel': 't1', 'countries': None}])
        self.assertEqual((r['model']['tunnels'][0]['servers'], 'countries' in r['model']['tunnels'][0]), (['s2', 's3', 's6'], False))
        r = self.ed(m, [{'op': 'countries', 'tunnel': 'v1', 'countries': ['de']}, {'op': 'lane', 'line': 'c2', 'on': False}])
        self.assertEqual((r['model']['openvpn'][0]['countries'], r['model']['channels'][1]['enabled'], r['results'][1]['code']),
                         (['de'], False, C('OWN-LANE-ONOFF')))
        self.assertNotIn('enabled', self.ed(r['model'], [{'op': 'lane', 'line': 'c2', 'on': True}])['model']['channels'][1])
        for op, want in (({'op': 'members', 'tunnel': 't1', 'servers': []}, None), ({'op': 'countries', 'tunnel': 't1', 'countries': []}, ('countries', 'country')),
                         ({'op': 'countries', 'tunnel': 't1', 'countries': ['DE']}, ('countries', 'country')), ({'op': 'lane', 'line': 'c1', 'on': False}, ('line', 'pair')),
                         ({'op': 'fallback', 'line': 'c1', 'on': True}, ('line', 'pair')), ({'op': 'lane_order', 'lines': ['c1']}, ('lines', 'lines')),
                         ({'op': 'members', 'tunnel': 'x', 'servers': []}, ('tunnel', 'unknown')), ({'op': 'members', 'tunnel': 't1', 'servers': ['h1']}, ('servers', 'unknown')),
                         ({'op': 'primary', 'line': 'c1', 'tunnel': 't2'}, ('tunnel', 'unknown')), ({'op': 'nope'}, ('op', 'op')), ('x', ('op', 'op')),
                         ({'op': 'enable', 'server': 's1', 'on': 1}, ('on', 'form')), ({'op': 'lane_name', 'line': 'c2', 'name': '<\x07'}, ('name', 'name'))):
            if want is None:
                self.assertTrue(self.ed(base(), [op])['ok'], op)
            else:
                self.assertEqual(self.why(base(), op)[:2], want, op)
        self.assertEqual(self.why(base(), {'op': 'fallback', 'line': 'c2', 'on': True}, dict(CTX_ON, stable=['dst_net676']))[:2], ('line', 'stable'))

    def test_batch_is_all_or_nothing_and_names_every_bad_operation(self):
        r = self.ed(base(), [{'op': 'enable', 'server': 's2', 'on': False}, {'op': 'enable', 'server': 'zz', 'on': False}, {'op': 'mode', 'proto': 'x'}])
        self.assertEqual([(e['i'], e['field'], e['why']) for e in r['errors']], [(1, 'server', 'unknown'), (2, 'proto', 'form')])
        self.assertEqual(self.ed(base(), [])['why'], 'form')
        self.assertEqual(self.ed(base(), {'a': 1})['why'], 'form')
        self.assertEqual(self.ed(base(), [{'op': 'lane', 'line': 'c2', 'on': True}] * 201)['why'], 'form')
        self.assertEqual(self.call('ov_servers.names_of', [{'op': 'add', 'host': ' DE77.Example.net '}, {'op': 'add', 'host': '203.0.113.1'},
                                                           {'op': 'edit', 'host': 'de77.example.net'}, {'op': 'pin', 'host': 'x.y'}, 'z']), ['de77.example.net'])

    def test_after_an_edit_the_walk_and_gl_follow(self):
        m = self.ed(base(), [{'op': 'order', 'proto': 'wg', 'ids': ['s3', 's2', 's1']}, {'op': 'mode', 'proto': 'wg', 'mode': 'list'}])['model']
        pick = self.call('ov_ctl.walk_pick', m, ov_ctl._st({}), 't1', 1000, ov_ctl._cfg({}), {}, [], False, True)
        self.assertEqual(pick[0], 's3')                                 # after s1 (the last) the order wraps to its top
        m['tunnels'][0]['active'] = 's3'
        self.assertEqual(self.call('ov_ctl.walk_pick', m, ov_ctl._st({}), 't1', 1000, ov_ctl._cfg({}), {}, [], False, True)[0], 's2')

    def test_random_batches_are_the_same_on_both_twins(self):
        """Random batches (fixed seed): no crash, the same answer and the same model on both twins, the invariants of an accepted batch."""
        rnd = random.Random(81)
        ids = ['s1', 's2', 's3', 's4', 's5', 's6', 'h1', 'h2', 'h3', 'h4', 'zz', None, 7, 'n1']
        tids, cs = ['t1', 't2', 'v1', 'v2', 'x'], ['de', 'ua', 'nl', 'DE', '', None, 'deu']
        p = rnd.choice

        def some(items, k):
            return [p(items) for _ in range(rnd.randint(0, k))]

        def op():
            o = p(['enable', 'remove', 'edit', 'pin', 'order', 'mode', 'members', 'countries', 'fallback', 'other_protocol', 'lane', 'lane_order',
                   'lane_name', 'primary', 'restore', 'add', 'add', 'nope'])
            out = {'op': o}
            if o in ('enable', 'lane', 'fallback', 'other_protocol'):
                out['on'] = p([True, False, False, 1, None])
            if o in ('enable', 'remove', 'edit', 'pin'):
                out['server'] = p(ids)
            if o in ('pin', 'order', 'mode'):
                out['proto'] = p(['wg', 'ovpn', 'x'])
            if o == 'order':
                out['ids'] = rnd.sample([x for x in ids if isinstance(x, str)], 3)
            if o == 'mode':
                out['mode'] = p(['list', 'fastest', 'x'])
            if o in ('members', 'countries', 'primary'):
                out['tunnel'] = p(tids)
            if o == 'members':
                out['servers'] = list(dict.fromkeys(x for x in some(ids, 5) if isinstance(x, str) and x != 'zz'))
            if o in ('countries', 'fallback'):
                out['countries'] = p([None, [], ['de'], ['ua', 'nl'], some(cs, 2), 'de'])
            if o in ('fallback', 'other_protocol', 'lane', 'lane_name', 'primary'):
                out['line'] = p(['c1', 'c2', 'c9'])
            if o == 'lane_order':
                out['lines'] = p([['c2'], ['c1'], [], 'c2'])
            if o in ('lane_name', 'edit'):
                out['name'] = p(['Имя', '', None, 'a' * 65, ' x ', 'b' + chr(7)])
            if o == 'restore':
                out['key'] = p(['wg:' + key('s2'), 'x', None])
            if o == 'edit':
                for k, v in (('country', p(cs)), ('host', p(['203.0.113.200', 'de77.example.net', '10.0.0.256', 'x'])), ('port', p([1, 65536, 443.0, '1', None])),
                             ('pub', p([PUB2, 'x'])), ('psk', p(['', PSK2, None])), ('transport', p(['udp', 'tcp', 'x'])), ('x509', p(['CN=a.example', '', '-x']))):
                    if rnd.random() < 0.25:
                        out[k] = v
            if o == 'add':
                out.update(proto=p(['wg', 'wg', 'ovpn']), host='203.0.113.%d' % rnd.randint(1, 60), port=p([51820, 1194, 0]), pub=p([PUB2, key('s1'), key('q%d' % rnd.randint(0, 9))]),
                           account=p(['i1', {'private_key': PRIV2, 'address': ['10.9.0.2/32']}, {}, None]), lines=some(tids[:4], 2), place=p(['first', 'last', None]),
                           profile=p(['v1', 'v2', 'v3']), transport=p(['udp', 'tcp']), x509=p(['CN=a.example', None]), ref=p(['n1', None]), country=p(cs), name=p(['Н', None]))
            return out
        good = 0
        m, sec = base(), dict(SEC)
        for i in range(260):
            ctx = dict(p([CTX_ON, CTX_OFF]), stable=p([[], ['dst_net676']]))
            r = self.call('ov_servers.edit', m, sec, [op() for _ in range(p([1, 1, 2]))], ctx, raw=True)
            if not r['ok']:
                continue
            good += 1
            m2 = r['model']
            by = {s['id'] for s in m2['servers']}
            self.assertEqual(len(by), len(m2['servers']))
            for x in m2['tunnels']:
                self.assertIn(x['active'], by)                                    # an active server always exists
                self.assertTrue(set(x['servers']) | set(x.get('other') or []) | set(x.get('out') or []) <= by)
                self.assertEqual(len(set(x['servers'])), len(x['servers']))
            for e in m2['openvpn']:
                hs = [s['id'] for s in e['servers'] + (e.get('out') or [])]
                self.assertEqual(len(set(hs)), len(hs))
            d = ov_model.desired(ov_model.effective(m2))                          # the state can always be built
            self.assertTrue({'ovw1', 'ovw2', 'ovo1', 'ovo2'} <= set(d['owned']))
            if len(m2['servers']) < 14:
                m, sec = m2, r['secrets']
        self.assertGreater(good, 25)


class Stage3View(Twin):
    def view(self, m, ctl=None, **f):
        facts = dict({'mode': 'on', 'now': 1000.04, 'ctl': ov_ctl.prune(ctl or {}, 1000, {}), 'cfg': {}, 'ovpn': {}, 'lanes': {}, 'login': ['v1']}, **f)
        v = self.call('ov_servers.view', m, facts)
        self.assertNotIn(SEC['key:i1'], json.dumps(v))
        self.by = {s['id']: s for s in v['servers']}
        self.line = {x['line']: x for x in v['lines']}
        return v

    LANES = {'dst_net676': {'character': 'normal', 'other_country': True, 'other_protocol': False}}

    def test_an_unedited_copy(self):
        v = self.view(base(), lanes=self.LANES)
        self.assertEqual((v['rev'], v['mode'], v['clock'], v['last_edit'], v['removed']), (0, 'on', 1000.0, None, []))
        self.assertEqual(v['order']['wg'], {'mode': 'fastest', 'mode_own': False, 'pin': None, 'ids': ['s1', 's2', 's3', 's4', 's5', 's6']})
        self.assertEqual([s['id'] for s in v['servers']], ['s1', 's2', 's3', 's4', 's5', 's6', 'h1', 'h2', 'h3', 'h4'])
        s1 = self.by['s1']
        self.assertEqual((s1['state'], s1['carries'], s1['n'], s1['origin'], s1['enabled'], s1['leaving'], s1['account']), ('carrier', ['c1'], 1, 'gl', True, None, 'i1'))
        self.assertEqual(self.by['s6']['lines'], [{'line': 'c2', 'tunnel': 't2', 'walk': False, 'why': 'country'}])
        self.assertEqual(self.by['h3']['profiles'], ['v1', 'v2'])
        self.assertEqual((self.by['h1']['name'], self.by['h1']['country'], self.by['h1']['state']), ('de1043.nordvpn.com', 'de', 'unknown'))
        c1, c2 = self.line['c1'], self.line['c2']
        self.assertEqual([(x['tunnel'], x['proto'], x['server'], x['walk'], x['dormant']) for x in c1['members']],
                         [('t1', 'wg', 's1', ['s2', 's3'], False), ('v1', 'ovpn', None, ['h1', 'h2', 'h3'], False)])
        self.assertEqual((c2['members'][0]['walk'], c2['fallback'], c2['off'], c2['end']), (['s5', 's6'], {'on': True, 'countries': None, 'locked': False}, 'pair', 'block'))
        self.assertEqual(v['accounts'], [{'id': 'i1', 'provider': 'nordvpn', 'address': ['10.5.0.2/32'], 'servers': 6}])
        p0 = v['profiles'][0]
        self.assertEqual({k: p0[k] for k in ('id', 'dev', 'servers', 'login', 'x509', 'origin')},
                         {'id': 'v1', 'dev': 'ovo1', 'servers': 3, 'login': True, 'x509': True, 'origin': 'gl'})
        self.assertEqual((p0['provider']['provider'], p0['provider']['by']), ('nordvpn', 'auto'))  # a12-111: the provider profile (test_ov_ovimp111)

    def test_lamps_pauses_and_the_real_walk(self):
        ctl = {'blocked': {'s2': 1600}, 'warm': {'ok': {'s3': 990}, 'fail': {'s5': 980}, 'last': 990}, 'rank': {'s3': [2, 1, 4.5], 's2': [0, 3, 30.0]},
               'fails': {'t2': 9}}
        ov = {'v1': {'dev': 'ovo1', 'verdict': 'alive', 'host': '198.51.100.2', 'now': ['198.51.100.2', 1194, 'udp'], 'held': {'198.51.100.1': 1100}}}
        v = self.view(base(), ctl, ovpn=ov, lanes=self.LANES, ping={'s1': [31, 995.0]})
        st = {k: x['state'] for k, x in self.by.items()}
        self.assertEqual(st, {'s1': 'carrier', 's2': 'pause', 's3': 'alive', 's4': 'dead', 's5': 'dead', 's6': 'unknown', 'h1': 'pause', 'h2': 'pause',
                              'h3': 'reserve', 'h4': 'unknown'})
        self.assertEqual((self.by['s2']['pause_left'], self.by['h1']['pause_left'], self.by['s3']['checked_ago']), (600, 100, 10))
        self.assertEqual((self.by['s3']['answers'], self.by['s3']['failures'], self.by['s3']['first_answer_s'], self.by['s2']['first_answer_s']), (2, 1, 4.5, None))
        self.assertEqual((self.by['s1']['ping_ms'], self.by['s1']['ping_ago'], self.by['s2']['ping_ms']), (31, 5, None))
        self.assertEqual(self.line['c1']['members'][0]['walk'], ['s3'])
        self.assertEqual(self.line['c1']['members'][1]['walk'], [])
        self.assertEqual(self.by['h3']['reserves'], ['c1'])
        self.assertEqual(v['servers'][0]['lines'][0]['walk'], True)

    def test_after_edits(self):
        e = Stage3Edit('ed')
        e.q = []
        m = e.ed(base(), [{'op': 'enable', 'server': 's1', 'on': False}, {'op': 'remove', 'server': 's4'}, {'op': 'enable', 'server': 's2', 'on': False},
                          {'op': 'remove', 'server': 'h3'}, {'op': 'mode', 'proto': 'wg', 'mode': 'list'}, {'op': 'lane', 'line': 'c2', 'on': True}])['model']
        ov = {'v1': {'dev': 'ovo1', 'verdict': 'alive', 'now': ['198.51.100.2', 1194, 'udp']}}
        v = self.view(m, ovpn=ov, lanes=self.LANES)
        self.assertEqual([(self.by[i]['leaving'], self.by[i]['state']) for i in ('s1', 's4', 'h3')], [('off', 'carrier'), ('remove', 'carrier'), ('remove', 'reserve')])
        self.assertEqual((self.by['s2']['state'], self.by['s2']['n'], self.by['s3']['n'], self.by['s2']['lines'][0]['why']), ('off', None, 1, 'off'))
        self.assertEqual((v['order']['wg']['mode'], v['order']['wg']['mode_own'], self.line['c1']['members'][0]['walk']), ('list', True, ['s3']))
        self.assertNotIn('s4', v['order']['wg']['ids'])
        self.assertEqual([x['proto'] for x in v['removed']], ['wg', 'ovpn'])
        m['channels'][1]['enabled'] = False
        m['channels'][0]['active'] = 'v1'
        for i in ('s1', 's2', 's3'):
            srv(m, i)['enabled'] = False
        v = self.view(m, ovpn=ov, lanes=self.LANES)
        self.assertEqual((self.line['c1']['members'][0]['dormant'], self.line['c2']['enabled'], self.by['s1']['state']), (True, False, 'off'))
        v = self.view(m, mode='off', lanes=self.LANES)
        self.assertEqual((self.by['s1']['carries'], v['mode'], self.by['s3']['state']), (None, 'off', 'off'))


class Stage3App(unittest.TestCase):
    """The RPC itself on both twins: servers_get, edit (revision, the same rid twice, busy, mode), secrets only in secrets.json 0600."""

    def rpc(self, twin, conf, ram, req, method='ownvpn'):
        argv = [sys.executable, str(PKG / 'py' / 'ov_main.py')] if twin == 'py' else [LUA, str(LIBLUA / 'ov_main.lua')]
        r = subprocess.run(argv + ['--conf', conf, '--ram', ram, 'rpc', method], input=json.dumps(req), capture_output=True, text=True,
                           encoding='utf-8', timeout=120)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        return json.loads(r.stdout)

    def scenario(self, twin):
        out = []
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)

            def put(name, v, where=conf):
                os.makedirs(where, exist_ok=True)
                with open(os.path.join(where, name), 'w', encoding='utf-8') as f:
                    json.dump(v, f)

            def get(name, where=conf):
                with open(os.path.join(where, name), encoding='utf-8') as f:
                    return json.load(f)

            def go(req, **k):
                a = self.rpc(twin, conf, ram, req, **k)
                out.append(a)
                return a
            a = go({'action': 'servers_get'})
            self.assertEqual((a['done'], a['why']), (False, 'no_copy'))
            put('model.json', base())
            put('secrets.json', SEC)
            put('mode.json', {'mode': 'on'})
            put('ovpn.json', {'v1': {'dev': 'ovo1', 'verdict': 'alive', 'now': ['198.51.100.1', 1194, 'udp']}}, ram)
            a = go({'action': 'servers_get'})
            self.assertEqual((a['done'], a['rev'], a['mode'], len(a['servers']), a['order']['wg']['mode']), (True, 0, 'on', 10, 'fastest'))
            ops = [{'op': 'enable', 'server': 's1', 'on': False}, {'op': 'remove', 'server': 'h2'}, {'op': 'pin', 'proto': 'wg', 'server': None},
                   {'op': 'add', 'proto': 'wg', 'host': '203.0.113.50', 'port': 51820, 'pub': PUB2, 'psk': PSK2, 'lines': ['t1'], 'country': 'de',
                    'account': {'private_key': PRIV2, 'address': ['10.9.0.2/32']}}]
            req = {'action': 'edit', 'base': 0, 'rid': 'abcd-0001', 'ops': ops}
            a = go(dict(req, rid='x'))
            self.assertEqual((a['done'], a['why'], a['code']), (False, 'form', C('OWN-EDIT-REFUSED')))
            a = go(dict(req, base=5))
            self.assertEqual((a['why'], a['rev']), ('revision', 0))
            a = go(dict(req, ops=ops + [{'op': 'remove', 'server': 'zz'}]))
            self.assertEqual((a['why'], a['errors'][0]['i']), ('ops', 4))
            self.assertEqual(get('model.json').get('own'), None)            # nothing was written
            a = go(req)
            self.assertEqual((a['done'], a['code'], a['rev'], a['leaving']), (True, C('OWN-STORE-SAVED'), 1, ['s1']))
            self.assertEqual([x['code'] for x in a['results']], [C('OWN-EDIT-LEAVING'), C('OWN-EDIT-REMOVED'), C('OWN-EDIT-ORDER'), C('OWN-EDIT-ADDED')])
            again = go(req)                                                # a lost answer: the same «Save» is never applied twice
            self.assertEqual(norm(again), norm(a))
            m, sec = get('model.json'), get('secrets.json')
            self.assertEqual((m['own']['rev'], m['own']['last']['rid'], m['store']['how'], len(m['servers'])), (1, 'abcd-0001', 'edit', 7))
            self.assertEqual((sec['key:i2'], sec['psk:s7']), (PRIV2, PSK2))
            self.assertNotIn(PRIV2, json.dumps([m, out]))
            self.assertNotIn(PSK2, json.dumps([m, out]))
            for n in ('secrets.json', 'secrets.prev.json'):
                self.assertEqual(os.stat(os.path.join(conf, n)).st_mode & 0o777, 0o600, n)
            with open(os.path.join(ram, 'events.log'), encoding='utf-8') as f:
                log = f.read()
            self.assertNotIn(PRIV2, log)
            self.assertIn(C('OWN-EDIT-LEAVING'), log)
            a = go({'action': 'servers_get'})
            self.assertEqual([x.get('leaving') for x in a['servers'] if x['id'] in ('s1', 's7')], ['off', None])
            self.assertEqual(a['last_edit']['rid'], 'abcd-0001')
            put('mode.json', {'mode': 'restoring'})
            a = go(dict(req, base=1, rid='abcd-0002', ops=[{'op': 'mode', 'proto': 'wg', 'mode': 'list'}]))
            self.assertEqual(a['why'], 'mode')
            put('mode.json', {'mode': 'off'})
            a = go(dict(req, base=1, rid='abcd-0003', ops=[{'op': 'mode', 'proto': 'wg', 'mode': 'list'}]))
            self.assertEqual((a['done'], a['rev'], get('model.json')['tunnels'][0]['active']), (True, 2, 's2'))  # off: settled at once
            self.assertNotIn('h2', [s['id'] for s in get('model.json')['openvpn'][0]['servers']])
            return [x for x in out if 'servers' not in x and 'mode' not in x]

    def test_python(self):
        self.scenario('py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(norm(self.scenario('lua')), norm(self.scenario('py')))


def hx(b):
    return {'__hex__': (b if isinstance(b, bytes) else b.encode('utf-8')).hex()}


def conf(priv=None, addr='10.5.0.2/16', pub=PUB2, ep='203.0.113.80:51820', extra='', peer_extra=''):
    return '[Interface]\n# NordVPN\nPrivateKey = %s\nAddress = %s\nDNS = 103.86.96.100\n%s\n[Peer]\nPublicKey = %s\nAllowedIPs = 0.0.0.0/0, ::/0\n' \
           'Endpoint = %s\nPersistentKeepalive = 25\n%s' % (priv or SEC['key:i1'], addr, extra, pub, ep, peer_extra)


CA = '-----BEGIN CERTIFICATE-----\nAAA\n-----END CERTIFICATE-----\n'
TLS = '-----BEGIN OpenVPN Static key V1-----\nbbb\n-----END OpenVPN Static key V1-----\n'


def ovpn(remotes, name='de77.nordvpn.com', ca=CA, cipher='AES-256-CBC', extra=''):
    return 'client\ndev tun\nproto udp\n%s\ncipher %s\nauth SHA512\nkey-direction 1\nauth-user-pass\nverify-x509-name CN=%s\nup /bin/evil\n%s<ca>\n%s</ca>\n' \
           '<tls-auth>\n%s</tls-auth>\n' % ('\n'.join('remote ' + x for x in remotes), cipher, name, extra, ca, TLS)


USEC = dict(SEC, **{'ovpn:v1': {'ca': CA, 'tls': TLS, 'user': 'u', 'password': 'p'}, 'ovpn:v2': {'ca': CA, 'tls': TLS, 'user': 'u', 'password': 'p'}})


def zipped(files, method=zipfile.ZIP_DEFLATED, level=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', method, compresslevel=level) as z:
        for n, d in files:
            z.writestr(n, d)
    return b.getvalue()


class Stage4Files(Twin):
    def umodel(self):
        m = base()
        m['identities'][0]['address'] = ['10.5.0.2/16']
        return m

    def test_parse_conf(self):
        it, why = self.call('ov_upload.parse_conf', conf(extra='MTU = 1400\nPostUp = rm -rf /', peer_extra='PresharedKey=' + PSK2))
        self.assertEqual((why, it['host'], it['port'], it['pub'], it['psk'], it['keepalive']), (None, '203.0.113.80', 51820, PUB2, PSK2, 25))
        self.assertEqual(it['account'], {'private_key': SEC['key:i1'], 'address': ['10.5.0.2/16'], 'mtu': 1400})
        self.assertNotIn('rm -rf', json.dumps(it))
        self.assertEqual(self.call('ov_upload.parse_conf', conf(addr='10.5.0.2/32, fd00::2/128').replace('\n', '\r\n'))[0]['account']['address'], ['10.5.0.2/32'])
        for text, want in ((conf(pub='x'), 'key'), (conf(priv='y'), 'key'), (conf(pub=SEC['key:i1']), 'key'), (conf(peer_extra='PresharedKey=z'), 'key'),
                           (conf(addr='fd00::2/128'), 'address'), (conf(addr='10.5.0.2/33'), 'address'), (conf(ep='[2001:db8::1]:51820'), 'endpoint'),
                           (conf(ep='1.2.3.4'), 'endpoint'), (conf(ep='berlin.de.wg.nordhold.net:51820'), 'pool'), (conf() + '[Peer]\nPublicKey=x\n', 'peers'),
                           ('[Interface]\n', 'peers'), ('[Other]\n', 'section'), ('hello', 'line'), ('x = 1', 'line'), ('', 'text'),
                           (conf(peer_extra='PublicKey = ' + PUB2), 'twice')):
            self.assertEqual(self.call('ov_upload.parse_conf', text), [None, want], text[:60])

    def test_unzip(self):
        files = [['a/de1.conf', conf()], ['nl.ovpn', ovpn(['198.51.100.77 1194'])], ['README.txt', 'hi'], ['big.conf', 'x' * 70000], ['__MACOSX/._a.conf', 'x'],
                 ['.hidden.conf', 'x'], ['dir/', '']]
        want = [['a/de1.conf', conf()], ['nl.ovpn', ovpn(['198.51.100.77 1194'])], ['README.txt', None], ['big.conf', None]]
        for method, level in ((zipfile.ZIP_DEFLATED, 9), (zipfile.ZIP_DEFLATED, 1), (zipfile.ZIP_STORED, None)):
            got = self.call('ov_upload.unzip', hx(zipped(files, method, level)))
            self.assertEqual(got, [want, None])
        # a long repetitive text (long back references) and an incompressible one (a stored block inside deflate), a short one (fixed codes)
        rnd = ''.join(chr(33 + (i * 7919 + i // 3) % 90) for i in range(3000))
        for text in ('# ' + 'ab' * 30000, rnd * 5, 'x', ''):
            got = self.call('ov_upload.unzip', hx(zipped([['t.conf', text]])))
            self.assertEqual(got, [[['t.conf', text]], None])

    def test_unzip_refuses(self):
        for data, want in ((b'', 'zip'), (b'PK\x03\x04' + b'x' * 50, 'zip'), (b'hello' * 10, 'zip')):
            self.assertEqual(self.call('ov_upload.unzip', hx(data)), [None, want])
        self.assertEqual(self.call('ov_upload.unzip', hx(zipped([['%d.conf' % i, 'x'] for i in range(101)]))), [None, 'zip_files'])
        for n in ('../x.conf', '/etc/x.conf', 'a/../../x.conf', 'C:x.conf'):
            self.assertEqual(self.call('ov_upload.unzip', hx(zipped([[n, 'x']]))), [None, 'zip_path'], n)
        b = bytearray(zipped([['x/y.conf', 'x']]))
        self.assertEqual(self.call('ov_upload.unzip', hx(bytes(b).replace(b'x/y.conf', b'x' + bytes([92]) + b'y.conf'))), [None, 'zip_path'])
        self.assertEqual(self.call('ov_upload.unzip', hx(zipped([['%d.conf' % i, 'x' * 60000] for i in range(18)]))), [None, 'zip_bomb'])
        z = zipped([['a.conf', 'A' * 5000]])
        at = z.rfind(b'PK\x01\x02')
        lie = bytearray(z)
        lie[at + 24:at + 28] = (10).to_bytes(4, 'little')         # the declared size lies: the stream gives more
        self.assertEqual(self.call('ov_upload.unzip', hx(bytes(lie))), [None, 'zip_bomb'])
        lie[at + 24:at + 28] = (6000).to_bytes(4, 'little')       # ... or less
        self.assertEqual(self.call('ov_upload.unzip', hx(bytes(lie))), [None, 'zip_bomb'])
        enc = bytearray(z)
        enc[at + 8] |= 1
        self.assertEqual(self.call('ov_upload.unzip', hx(bytes(enc))), [None, 'zip_encrypted'])
        torn = bytearray(z)
        torn[60:80] = b'\xff' * 20
        self.assertEqual(self.call('ov_upload.unzip', hx(bytes(torn)))[0], None)

    def test_preview(self):
        res = {'__map__': {'de77.example.net': '203.0.113.77', 'nl9.nordvpn.com': '198.51.100.99'}}
        files = [['de80.nordvpn.com.conf', hx(conf())], ['other.conf', hx(conf(priv=PRIV2, pub=PSK2, ep='de77.example.net:443'))],
                 ['again.conf', hx(conf())], ['known.conf', hx(conf(pub=key('s1'), ep='203.0.113.1:51820'))], ['lost.conf', hx(conf(pub=PSK2, ep='nope.example:1'))],
                 ['addr.conf', hx(conf(addr='10.7.0.2/32'))], ['nl9.nordvpn.com.udp.ovpn', hx(ovpn(['nl9.nordvpn.com 1194', '198.51.100.99 443 tcp'], 'nl9.nordvpn.com'))],
                 ['x.ovpn', hx(ovpn(['198.51.100.1 1194'], 'de1043.nordvpn.com'))], ['own.ovpn', hx(ovpn(['198.51.100.50'], ca=CA.replace('AAA', 'ZZZ')))],
                 ['cert.ovpn', hx(ovpn(['198.51.100.50'], extra='<cert>\nx\n</cert>\n'))], ['names.ovpn', hx(ovpn(['nope.example 1194']))],
                 ['bad.conf', hx(b'\xff\xfe')], ['big.conf', None], ['pic.png', None]]
        stash, rows, names = self.call('ov_upload.items', files, self.umodel(), USEC, res)
        self.assertEqual([(r['file'], r['result'], r.get('why')) for r in rows],
                         [('de80.nordvpn.com.conf', 'account', None), ('other.conf', 'new', None), ('again.conf', 'dup', 'upload'), ('known.conf', 'dup', 'dup'),
                          ('lost.conf', 'bad', 'resolve'), ('addr.conf', 'bad', 'address'), ('nl9.nordvpn.com.udp.ovpn', 'account', None),
                          ('nl9.nordvpn.com.udp.ovpn', 'account', None), ('x.ovpn', 'dup', 'dup'), ('own.ovpn', 'new', None),  # a12-111: another provider = a new account
                          ('cert.ovpn', 'bad', 'client_cert'), ('names.ovpn', 'bad', 'resolve'), ('bad.conf', 'bad', 'text'), ('big.conf', 'bad', 'size'),
                          ('pic.png', 'bad', 'type')])
        by = {r['n']: r for r in rows}
        self.assertEqual((by[0]['account'], by[0]['account_new'], by[0]['country'], by[0]['name'], by[0]['code']), ('i1', False, 'de', 'de80.nordvpn.com', C('OWN-EDIT-ADDED')))
        self.assertEqual((by[1]['account'], by[1]['account_new'], by[1]['host'], by[1]['host_name'], by[1]['port']), (None, True, '203.0.113.77', 'de77.example.net', 443))
        self.assertEqual((by[3]['dup'], by[8]['dup']), ('s1', 'h1'))
        self.assertEqual((by[6]['country'], by[6]['profile'], by[6]['host_name'], by[7]['transport']), ('nl', 'v1', 'nl9.nordvpn.com', 'tcp'))
        self.assertEqual(sorted(stash), ['0', '1', '6', '7', '9'])
        self.assertEqual(names, {'de77.example.net': '203.0.113.77', 'nl9.nordvpn.com': '198.51.100.99'})
        text = json.dumps([rows, names])
        for secret in (SEC['key:i1'], PRIV2, 'BEGIN', 'password'):
            self.assertNotIn(secret, text)
        # ... and then the owner adds them
        ops = [{'op': 'add', 'from': {'token': 'T', 'n': n}, 'lines': ['t1'] if n < 2 else ['v1'], 'name': 'Имя' if n == 1 else None} for n in (0, 1, 6, 7)]
        r = self.call('ov_servers.edit', self.umodel(), USEC, ops, dict(CTX_ON, resolved=names, stash={'T': {'items': stash, 'names': names}}), raw=True)
        self.assertTrue(r['ok'], r)
        m = r['model']
        self.assertEqual([(s['id'], s['origin'], s.get('label'), s['identity'], s['host']) for s in m['servers'][-2:]],
                         [('s7', 'file', 'de80.nordvpn.com', 'i1', '203.0.113.80'), ('s8', 'file', 'Имя', 'i2', '203.0.113.77')])
        h = m['openvpn'][0]['servers'][-1]
        self.assertEqual((h['origin'], h['host'], h['port'], h['proto'], h['x509'], h['country']), ('file', '198.51.100.99', 443, 'tcp', 'CN=nl9.nordvpn.com', 'nl'))
        self.assertEqual(r['secrets']['key:i2'], PRIV2)
        self.assertNotIn(PRIV2, json.dumps(m))
        bad = self.call('ov_servers.edit', self.umodel(), USEC, [{'op': 'add', 'from': {'token': 'T', 'n': 3}, 'lines': []}], CTX_ON, raw=True)
        self.assertEqual(bad['errors'][0]['why'], 'token')

    def test_removed_server_comes_back_as_the_preview_promised(self):
        """Review 26.11: a removed WireGuard record (del, still under the traffic, mode on: not purged yet) is no duplicate - the preview
        says ADDED and the add really adds it (the tomb goes); an OpenVPN host a process still stands on stays a duplicate in both."""
        r = self.call('ov_servers.edit', self.umodel(), USEC, [{'op': 'remove', 'server': 's1'}, {'op': 'remove', 'server': 'h1'}], CTX_ON, raw=True)
        m = r['model']
        self.assertEqual((srv(m, 's1')['del'], r['leaving']), (True, ['h1', 's1']))
        files = [['back.conf', hx(conf(pub=key('s1'), ep='203.0.113.1:51820'))], ['back.ovpn', hx(ovpn(['198.51.100.1 1194'], 'de1043.nordvpn.com'))]]
        stash, rows, names = self.call('ov_upload.items', files, m, USEC, {'__map__': {}})
        self.assertEqual([(x['result'], x['code'], x['dup']) for x in rows], [('account', C('OWN-EDIT-ADDED'), None), ('dup', C('OWN-EDIT-DUP'), 'h1')])
        ctx = dict(CTX_ON, resolved=names, stash={'T': {'items': stash, 'names': names}})
        r = self.call('ov_servers.edit', m, USEC, [{'op': 'add', 'from': {'token': 'T', 'n': 0}, 'lines': ['t1']}], ctx, raw=True)
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['results'][0], {'i': 0, 'code': C('OWN-EDIT-ADDED'), 'id': 's7'})
        self.assertEqual((srv(r['model'], 's7')['host'], [x['key'] for x in r['model']['own']['removed']]), ('203.0.113.1', ['ovpn:198.51.100.1:1194:udp']))
        bad = self.call('ov_servers.edit', m, USEC, [{'op': 'add', 'proto': 'ovpn', 'host': '198.51.100.1', 'port': 1194, 'transport': 'udp', 'profile': 'v1',
                                                      'x509': 'CN=de1043.nordvpn.com', 'lines': ['v1']}], CTX_ON, raw=True)
        self.assertEqual((bad['errors'][0]['why'], bad['errors'][0]['code']), ('dup', C('OWN-EDIT-DUP')))

    def test_kind_and_names(self):
        for n, d, want in (('a.ZIP', b'x', 'zip'), ('a.conf', b'x', 'file'), ('a.ovpn', b'PK\x03\x04', 'zip'), ('a.exe', b'x', None)):
            self.assertEqual(self.call('ov_upload.kind', n, hx(d)), want)
        for n, want in (('a.conf', True), ('Сервер 1.conf', True), ('a/b.conf', False), ('a' + chr(92) + 'b.conf', False), ('', False), ('x' * 129, False), ('a' + chr(10), False)):
            self.assertEqual(self.call('ov_upload.name_safe', n), want)


class Stage4App(Stage3App):
    """The upload through the RPC of both twins: text in the request, an uploaded zip, the token, what stays on disk."""

    def scenario(self, twin):
        out = []
        with tempfile.TemporaryDirectory() as d:
            conf_, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf_)
            m = base()
            m['identities'][0]['address'] = ['10.5.0.2/16']
            for n, v in (('model.json', m), ('secrets.json', USEC), ('mode.json', {'mode': 'on'})):
                with open(os.path.join(conf_, n), 'w') as f:
                    json.dump(v, f)

            def go(req):
                a = self.rpc(twin, conf_, ram, req)
                out.append(dict(a, token=len(a.get('token') or '')))
                return a
            self.assertEqual([go({'action': 'parse', 'name': n, 'text': x})['why'] for n, x in (('a.exe', 'x'), ('../a.conf', 'x'), ('a.conf', 'x' * 48001), ('z.zip', 'PK'))],
                             ['type', 'type', 'size', 'zip'])
            self.assertEqual(go({'action': 'parse', 'name': 'a.zip'})['why'], 'missing')
            a = go({'action': 'parse', 'name': 'de80.nordvpn.com.conf', 'text': conf()})
            self.assertEqual((a['done'], a['code'], a['items'][0]['result'], a['expires']), (True, C('OWN-UPLOAD-READY'), 'account', 900))
            path = os.path.join(ram, 'upload-%s.json' % a['token'])
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            up = os.path.join('/tmp', 'homensai-ov-upload')
            with open(up, 'wb') as f:
                f.write(zipped([['x.conf', conf(priv=PRIV2, pub=PSK2, ep='203.0.113.81:51820')], ['y.conf', 'bad']]))
            b = go({'action': 'parse', 'name': 'x.zip'})
            self.assertEqual([(x['file'], x['result']) for x in b['items']], [('x.conf', 'new'), ('y.conf', 'bad')])
            self.assertFalse(os.path.exists(up))                                  # erased at once
            os.symlink('/etc/passwd', up)
            self.assertEqual(go({'action': 'parse', 'name': 'x.zip'})['why'], 'missing')  # never through a link
            self.assertFalse(os.path.lexists(up))                                 # the link itself erased (review 26.11)
            e = go({'action': 'edit', 'base': 0, 'rid': 'file-0001', 'ops': [{'op': 'add', 'from': {'token': a['token'], 'n': 0}, 'lines': ['t1']},
                                                                             {'op': 'add', 'from': {'token': b['token'], 'n': 0}, 'lines': []}]})
            self.assertEqual((e['done'], [x['id'] for x in e['results']]), (True, ['s7', 's8']))
            self.assertFalse([n for n in os.listdir(ram) if n.startswith('upload-')])  # used = erased
            with open(os.path.join(conf_, 'secrets.json')) as f:
                self.assertEqual(json.load(f)['key:i2'], PRIV2)
            c = go({'action': 'parse', 'name': 'q.conf', 'text': conf(pub=PRIV2)})
            go({'action': 'parse_drop', 'token': c['token']})
            go({'action': 'parse_drop', 'token': '../../x'})
            self.assertFalse([n for n in os.listdir(ram) if n.startswith('upload-')])
            for _ in range(6):
                go({'action': 'parse', 'name': 'q.conf', 'text': conf(pub=PRIV2)})
            self.assertEqual(len([n for n in os.listdir(ram) if n.startswith('upload-')]), 4)  # a few, never a pile of keys
            with open(os.path.join(ram, 'events.log'), encoding='utf-8') as f:
                log = f.read()
            for secret in (PRIV2, SEC['key:i1']):
                self.assertNotIn(secret, json.dumps(out) + log)
        return out


class Stage4UploadReader(Stage3App):
    """Review 26.11 (cgi-upload writes /tmp/homensai-ov-upload as root): the reader never trusts that name - a hard link to another file,
    a file of another owner, a link, a pipe: refused as no file ('missing'), the other file untouched, nothing left behind; both twins."""

    def scenario(self, twin):
        out = []
        up = os.path.join('/tmp', 'homensai-ov-upload')
        with tempfile.TemporaryDirectory() as d:
            conf_, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf_)
            m = base()
            m['identities'][0]['address'] = ['10.5.0.2/16']
            for n, v in (('model.json', m), ('secrets.json', USEC), ('mode.json', {'mode': 'on'})):
                with open(os.path.join(conf_, n), 'w') as f:
                    json.dump(v, f)
            other = os.path.join(d, 'other.conf')                    # a file of the router the upload name must never reach
            with open(other, 'w') as f:
                f.write(conf(priv=PRIV2, pub=PSK2, ep='203.0.113.82:51820'))

            def go(name='x.conf'):
                a = self.rpc(twin, conf_, ram, {'action': 'parse', 'name': name})
                out.append(dict(a, token=len(a.get('token') or '')))
                self.assertFalse(os.path.lexists(up), name)                                     # erased at once, whatever it was
                self.assertFalse([n for n in os.listdir(ram) if n == 'upload.in'], name)       # nothing left in the RAM directory
                return a
            cases = [('hard link', lambda: os.link(other, up)), ('link', lambda: os.symlink(other, up)), ('pipe', lambda: os.mkfifo(up))]
            if hasattr(os, 'geteuid') and os.geteuid() == 0:
                def foreign():
                    shutil.copy(other, up)
                    os.chown(up, 65534, 65534)
                cases.append(('another owner', foreign))
            try:
                for what, make in cases:
                    make()
                    self.assertEqual(go()['why'], 'missing', what)
                    with open(other) as f:
                        self.assertIn('203.0.113.82', f.read(), what)
                    self.assertEqual(os.stat(other).st_nlink, 1, what)
                shutil.copy(other, up)                                                          # the real upload still works
                a = go()
                self.assertEqual((a['done'], a['items'][0]['result']), (True, 'new'))
            finally:
                if os.path.lexists(up):
                    os.remove(up)
        return out

    def test_python(self):
        self.scenario('py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(norm(self.scenario('lua')), norm(self.scenario('py')))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class Stage4UploadLs(unittest.TestCase):
    """The Lua reader checks the moved upload by `ls -lnd <file>` + `ls -lnd <dir>` (Python uses lstat / fstat): the exact BusyBox lines of
    the target router (GL-MT3000, 26.11.2026; columns padded with spaces) and GNU ls - a regular file, one link, the directory's uid."""
    FILE = '-rw-rw-r--    1 0        0              110 Aug 19  2025 /etc/hosts'
    RAMD = 'drwx------    4 0        0              600 Nov 26 01:08 /var/run/homensai-ov'
    TMP = 'drwxrwxrwt   37 0        0             1500 Nov 26 01:08 /tmp'
    LINK = 'lrwxrwxrwx    1 0        0               16 Sep 24 09:46 /etc/resolv.conf -> /tmp/resolv.conf'

    def test_busybox_and_gnu(self):
        f, d = self.FILE, self.RAMD
        cases = [
            (f + '\n' + d + '\n', True), (f + '\n' + self.TMP + '\n', True),            # BusyBox: regular, 1 link, uid 0 = the directory's
            ('-rw-r--r-- 1 0 0 110 Nov 26 01:08 /w/upload.in\ndrwx------ 2 0 0 60 Nov 26 01:08 /w\n', True),   # GNU ls
            ('-rw-r--r--. 1 0 0 110 Nov 26 01:08 /w/upload.in\ndrwx------. 2 0 0 60 Nov 26 01:08 /w\n', True),  # GNU, SELinux mark
            (self.LINK + '\n' + d + '\n', False),                                             # a link
            (self.TMP + '\n' + d + '\n', False), (d + '\n' + d + '\n', False),                 # a directory
            (f.replace('    1 0 ', '    2 0 ') + '\n' + d + '\n', False),                     # a hard link (2 links)
            (f.replace('    1 0        0', '    1 1000     0') + '\n' + d + '\n', False),     # another owner
            (f + '\n' + d.replace('    4 0 ', '    4 65534 ') + '\n', False),                 # the directory of another owner
            (d + '\n' + f + '\n', False), (f + '\n' + self.LINK + '\n', False),             # the order / the directory is no directory
            (f + '\n', False), ('', False), (' ' + f + '\n' + d + '\n', False),
        ]
        self.assertEqual(cases[7][0].split()[1], '2')
        self.assertEqual(cases[8][0].split()[2], '1000')
        self.assertEqual(cases[9][0].split('\n')[1].split()[2], '65534')
        r = subprocess.run([LUA, str(HERE / 'ov_driver_srv.lua'), str(LIBLUA), 'lsnd'], input=json.dumps([c[0] for c in cases]),
                           capture_output=True, text=True, env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        self.assertEqual(json.loads(r.stdout), [c[1] for c in cases])


class Stage5Lines(Twin):
    """The lines: the lane controller uses the fallback countries the owner chose, in his order; off lanes never reach it."""

    def lanes(self, m, st=None, lcfg=None, now=1000):
        lc = {'dst_net676': dict({'character': 'normal', 'other_country': True, 'other_protocol': False, 'return_after': 0}, **(lcfg or {}))}
        c = {'attempts_per_min': 99, 'restart': 'off', 'budget_lane': 99}
        return self.call('ov_ctl.decide_lanes', ov_model.effective(m), ov_ctl._st(dict({'fails': {'t2': 9}}, **(st or {}))), {'v2': True}, now, c, lc, True, {})

    def test_lane_walk(self):
        m = edited()
        m['servers'] += [wg('s7', '203.0.113.7', 'pl'), wg('s8', '203.0.113.8', 'ro')]
        m['tunnels'][1]['other'] = ['s6', 's7', 's8']
        self.assertEqual(self.lanes(m)[0]['server'], 's5')                                         # its own country first
        # a12-83 R82-06 (W1): the blocks below were struck in THIS failure episode of the lane (an earlier episode's block never skips)
        b = {'blocked': {'s4': 5000, 's5': 5000}, 'strikes': {'s4': [1, 990], 's5': [1, 990]}, 'walk_ep': {'t2': 980}}
        act = self.lanes(m, b)[0]
        self.assertEqual((act['server'], act['code']), ('s6', C('OWN-LANE-OTHER-COUNTRY')))        # any other country, the list order
        old = self.lanes(m, {'blocked': {'s4': 5000, 's5': 5000}})[0]
        self.assertEqual((old['server'], old['code']), ('s5', C('OWN-SERVER-CHANGE')))             # blocked before: own country first
        m['tunnels'][1]['fallback'] = ['ro', 'nl']
        self.assertEqual(self.lanes(m, b)[0]['server'], 's8')                                      # only the chosen ones, in the owner's order
        b['blocked'].update(s8=5000, s6=5000)
        b['strikes'].update(s8=[1, 990], s6=[1, 990])
        act = self.lanes(m, b)[0]
        self.assertEqual((act['do'], act['notes'][0]['code']), ('none', C('OWN-LANE-DOWN')))       # exhausted = blocked, never the pair
        self.assertEqual(self.lanes(m, b, {'other_protocol': True})[0]['tunnel'], 'v2')
        srv(m, 's8')['enabled'] = False
        self.assertEqual(self.lanes(m, {'blocked': {'s4': 5000, 's5': 5000}, 'strikes': {'s4': [1, 990], 's5': [1, 990]},
                                        'walk_ep': {'t2': 980}})[0]['server'], 's6')
        m['channels'][1]['enabled'] = False
        self.assertEqual(self.lanes(m)[0]['do'], 'none')

    def test_off_lane_is_one_constant(self):
        """Owner 25.11: an off lane's traffic goes to the pair; «block» instead = ov_model.LANE_OFF, nothing else."""
        m = edited()
        m['channels'][1]['enabled'] = False
        self.assertEqual(ov_model.LANE_OFF, 'pair')
        ov_model.LANE_OFF = 'block'
        try:
            d = ov_model.desired(ov_model.effective(m))
        finally:
            ov_model.LANE_OFF = 'pair'
        self.assertEqual((d['holes'], [x['set'] for x in d['lanes']], [x['prio'] for x in d['rules']], [x['dev'] for x in d['links']]),
                         ([5202], ['dst_net676'], [5200, 5212, 5290], ['ovw1']))

    def test_pin_and_mode_in_a_lane(self):
        m = edited(order={'wg': {'pin': 's9'}})
        m['servers'].append(wg('s9', '203.0.113.9', 'ua'))
        m['tunnels'][1]['servers'] = ['s4', 's5', 's9']
        self.assertEqual(self.lanes(m, {'warm': {'ok': {'s5': 999}, 'last': 999}})[0]['server'], 's9')
        self.assertEqual(self.lanes(m, {'blocked': {'s9': 5000}})[0]['server'], 's5')              # a pinned one that failed is not first
        m['own']['order']['wg'] = {'mode': 'list'}
        m['tunnels'][1]['servers'] = ['s4', 's9', 's5']
        self.assertEqual(self.lanes(m, {'warm': {'ok': {'s5': 999}, 'last': 999}})[0]['server'], 's9')


class Stage6Ping(Stage3App):
    """The last measured ping: only a really answered probe through the tunnel of the server, never a pending change; RAM only."""

    def step(self, twin, ram, model, probes, pending, now):
        case = {'model': model, 'probes': probes, 'pending': pending, 'now': now, 'ram': ram}
        if twin == 'py':
            sys.path.insert(0, str(PKG / 'py'))
            import ov_main
            app = ov_main.App(ram, ram, out=lambda _l: None)
            app.ping_note(model, probes, {'pending': pending}, now)
        else:
            r = subprocess.run([LUA, str(HERE / 'ov_driver_srv.lua'), str(LIBLUA), 'ping'],
                               input=json.dumps(case), capture_output=True, text=True, env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
            if r.returncode != 0:
                raise AssertionError(r.stderr[-1500:])
        p = os.path.join(ram, 'ping.json')
        if not os.path.exists(p):
            return {}
        with open(p) as f:
            return json.load(f)

    def scenario(self, twin):
        m = base()
        out = []
        with tempfile.TemporaryDirectory() as ram:
            out.append(self.step(twin, ram, m, {'t1': {'ok': True, 'rtt': 31.27}, 't2': {'ok': True}, 'v1': {'ok': True}}, {}, 100.04))
            self.assertEqual(out[-1], {'s1': [31.3, 100.0]})
            m['tunnels'][0]['active'] = 's2'
            out.append(self.step(twin, ram, m, {'t1': {'ok': True, 'rtt': 12.0}}, {'t1': ['server', 's2', 99, 0, 0, False]}, 110))
            self.assertEqual(out[-1], {'s1': [31.3, 100.0]})           # being judged: says nothing about s2
            out.append(self.step(twin, ram, m, {'t1': {'ok': True, 'rtt': 12.0, 'passive': True}, 't2': {'ok': False, 'rtt': 5.0}}, {}, 115))
            self.assertEqual(out[-1], {'s1': [31.3, 100.0]})
            out.append(self.step(twin, ram, m, {'t1': {'ok': True, 'rtt': 12.0}, 't2': {'ok': True, 'rtt': 40.0}}, {}, 120))
            self.assertEqual(out[-1], {'s1': [31.3, 100.0], 's2': [12.0, 120.0], 's4': [40.0, 120.0]})
            m['servers'] = m['servers'][1:]
            out.append(self.step(twin, ram, m, {'t1': {'ok': True, 'rtt': 12.5}}, {}, 130))
            self.assertEqual(out[-1], {'s2': [12.5, 130.0], 's4': [40.0, 120.0]})
        return out


class KillSwitchOffLane(unittest.TestCase):
    """Review 26.11: the routing kill switch (blackhole per table + the pair rule `iif br-lan`) of cmd_early, cmd_boot and the tick repair
    (after a firewall reload wiped the nft table) covers the same set - the EFFECTIVE model, what the plans build: a lane the owner switched
    off (LANE_OFF 'pair') gets no blackhole (its traffic goes with the pair, behind the pair's rule and blackhole); the pair and the live
    lane are covered. Both twins; the old code blackholed the off lane's table at early / boot only (a table no plan owns)."""

    def model(self):
        m = base()
        m['channels'].append({'id': 'c3', 'role': 'lane', 'table': 5203, 'prio': 5213, 'mark': '0x00030000', 'members': ['t2'],
                              'active': 't2', 'enabled': False, 'targets': {'set': 'dst_net677', 'list': '/etc/y.list'}})
        return m

    def run_cmd(self, twin, cmd):
        with tempfile.TemporaryDirectory() as d:
            conf, ram = os.path.join(d, 'c'), os.path.join(d, 'r')
            os.makedirs(conf)
            os.makedirs(ram)
            if twin == 'py':
                import ov_main
                seen = []

                class Stop(Exception):
                    pass

                def stop(*_a, **_k):
                    raise Stop()
                app = ov_main.App(conf, ram, out=lambda _l: None)
                app.ctx.run = lambda argv, *a, **k: (seen.append(' '.join(argv)), (0, '', ''))[1]
                app.mode = lambda: 'on'
                app.mode_allowed = lambda: {'ok': True, 'bad': False}
                app.model = lambda: self.model()
                app.want = lambda m, only=None: {}
                app.gate = lambda boot=False: {'ok': True, 'reasons': [], 'unread': []}
                app.boot_notes = lambda m: None
                app.own_sync = lambda m: None
                app.own_purge = lambda m: m
                app.tick_gate = lambda now: None
                if cmd == 'cmd_tick':
                    app.kernel = lambda m: {'observed': {'nft_present': False, 'links': []}}
                    app.converge = stop
                else:
                    app.kernel = stop
                with self.assertRaises(Stop):
                    getattr(app, cmd)()
            else:
                r = subprocess.run([LUA, str(HERE / 'ov_driver_srv.lua'), str(LIBLUA), 'killswitch'],
                                   input=json.dumps({'conf': conf, 'ram': ram, 'model': self.model(), 'cmd': cmd}), capture_output=True,
                                   text=True, env=dict(os.environ, OV_MAIN_LIB='1'), timeout=60)
                if r.returncode != 0:
                    raise AssertionError(r.stderr[-1500:])
                seen = json.loads(r.stdout)
        holes = sorted(x.split()[-3] for x in seen if x.startswith('ip route replace blackhole default'))
        rules = sorted(x for x in seen if x.startswith('ip rule add'))
        return {'holes': holes, 'rules': rules}

    def scenario(self, twin):
        got = {cmd: self.run_cmd(twin, cmd) for cmd in ('cmd_early', 'cmd_boot', 'cmd_tick')}
        want = {'holes': ['5201', '5202'], 'rules': ['ip rule add priority 5290 iif br-lan lookup 5201']}
        for cmd, v in got.items():
            self.assertEqual(v, want, cmd)       # the same coverage everywhere: the pair + the live lane, never the off lane's table
        return got

    def test_python(self):
        self.scenario('py')

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin(self):
        self.assertEqual(self.scenario('lua'), self.scenario('py'))


if __name__ == '__main__':
    unittest.main()
