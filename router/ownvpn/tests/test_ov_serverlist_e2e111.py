# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 serverlist e2e (owner 01.12 ~20:30: «Протестируй, что наш модуль контроля списка серверов работает,
записывается во флеш, не теряется и гарантирует работу интернета»). END-TO-END scenarios of the server-list control - the auto-pool
(ov_autopool), the pool-address proof (ov_proof F1, VPN-OWN-681) and the walk over that list (ov_ctl through ov_stateful110) - on the
recorded NordVPN answers of 01.12.2026 (fixtures/nordkeys: Kyiv 12 servers, Berlin; the MT6000 copy fixtures/mt6000_20261201_masked.json).
Tests only; the product is not changed. Python is the reference; the Lua twin answers alike where its drivers reach (nordpool, mt6000fit,
serverlist111).
  SL-A  fill -> on flash (<conf>/model.json, the durable write: temporary file -> fsync -> rename -> fsync of the directory) -> a boot
        (a new daemon, a new RAM) -> the list identical (ids, keys, stations, origin, area); the dead memory rides on the copy (own.apdead) and
        a full city takes nothing back; nothing is written by the first run after the boot
  SL-B  the power cut in the middle of the write (the temporary file whole or torn, no rename): the boot reads the previous whole list,
        the leftovers go (VPN-OWN-381), the next run makes the change again; never an empty / torn list
  SL-C  a server dies / is retired (not in the list; a pool server: NXDOMAIN = VPN-OWN-681) / moves (VPN-OWN-692) / changes its key
        (VPN-OWN-690 for an owner's server; an auto server is replaced): replaced or updated, the owner's servers stay first and are never
        removed, the ids stay (the walk memory)
  SL-D  the internet: after every change of a 24 h churn the carried server is still in its tunnel, no tunnel is empty, the owner's
        servers first; the walk (ov_stateful110: the REAL ov_ctl + executor) over owner + auto servers when every auto server dies, when
        every owner server dies, when every WireGuard server dies: never direct (I-NODIRECT), the LAN carried again within the bound
  SL-E  flash wear: durable writes per hour - normal operation (24 h) and churn (an auto server dies every 10 min, 24 h)
  SL-F  the provider API unreachable for 3 days: no flash write, no server of the owner removed, said once per streak (VPN-OWN-685),
        never a request outside our tunnel; the list keeps working; the API back = filled again; a dead auto server leaves at once (no replacement until the API
        answers), the failing runs every FAIL_GAP (15 min) - autopool-low SL-F2
  SL-G  a lowered autopool_max trims the lists at the next tick (the carried and the recently good kept, never an owner's; the API down too)
  SL-H  1000 replacement cycles: ONE copy file overwritten, the same order of bytes, <= autopool_max, the dead marks bounded"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str((PKG / 'py').resolve()))
sys.path.insert(0, str(HERE))
import ov_autopool as AP  # noqa: E402
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_import  # noqa: E402
import ov_main  # noqa: E402
import ov_proof  # noqa: E402
import ov_stateful110 as S  # noqa: E402
import test_ov_mt6000fit111 as MF  # noqa: E402
import test_ov_nordpool111 as NP  # noqa: E402
import ov_usb as U  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
norm, codes_said, resp, kind = NP.norm, NP.codes_said, NP.resp, NP.kind
OWNER_WG = ('s1', 's2')
OWNER_OV = ('h1',)


def lua_sl(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_serverlist111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-3000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


class Drv:
    """The Python App driven step by step (the steps of test_ov_nordpool111.run_py), recorded for the Lua replay; flash writes counted."""

    def __init__(self, conf, ram, root):
        self.conf, self.ram, self.root = conf, ram, root
        self.said, self.steps, self.res = [], [], []
        self.clock = {'now': 0, 'wall': 1800000000}
        self.box = {'resp': {}, 'calls': []}
        self.writes = []  # (now, path relative to conf) of every durable write into the flash directory

        def run(argv, stdin=None, timeout=None, max_out=None):
            self.box['calls'].append(list(argv))
            r = self.box['resp'].get(kind(argv))
            return (1, '', '') if r is None else (r[0], r[1], '')
        self.a = ov_main.App(conf, ram, out=self.said.append)
        self.a.root = root
        self.a.ctx.clock = lambda: self.clock['now']
        self.a.ctx.wall = lambda: self.clock['wall']
        self.a.ctx.run = run

    def step(self, st):
        self.steps.append(copy.deepcopy(st))
        self.clock['now'] = st['now']
        if isinstance(st.get('wall'), int):
            self.clock['wall'] = st['wall']
        for k, v in (st.get('set') or {}).items():
            self.a.settings[k] = v
        self.box['resp'] = st.get('resp') or {}
        self.box['calls'] = []
        if st.get('egress'):
            ov_exec.write_json(os.path.join(self.ram, 'egress.json'), {'v': 1, 'up': st['now'], 'devs': [
                {'dev': 'ovo1', 'tunnel': 'v1', 'role': 'pair', 'ok': st['now']}]}, sync=False)
        for name, v in (st.get('files') or {}).items():
            ov_exec.write_json(os.path.join(self.ram, name), v, sync=False)
        real = ov_exec.write_bytes
        conf = os.path.abspath(self.conf)

        def counted(path, data, sync=True, mode=0o600, tmp=None):
            if os.path.abspath(path).startswith(conf + os.sep):
                self.writes.append((st['now'], os.path.relpath(path, conf).replace(os.sep, '/')))
            return real(path, data, sync, mode, tmp)
        with mock.patch.object(ov_exec, 'write_bytes', counted):
            if st['op'] == 'autopool':
                r = AP.run(self.a, st.get('bg') is True)
            elif st['op'] == 'tick':
                self.a._autopool_next = None
                r = AP.tick(self.a)
            else:
                r = {'settings': {}}
                AP.status(self.a, r, None)
        out = {'r': r, 'calls': self.box['calls']}
        self.res.append(out)
        return out

    def model(self):
        return ov_exec.read_json(os.path.join(self.conf, 'model.json'))

    def spawned(self):
        """The daemon asked for `autopool-bg` (tests: <root>/autopool-spawned.json) -> True once."""
        p = os.path.join(self.root, 'autopool-spawned.json')
        if os.path.exists(p):
            os.remove(p)
            return True
        return False


def new_dirs(t, mdl, settings=None):
    return NP.dirs(t, mdl, dict({'autopool_max': 3}, **(settings or {})))


def boot_ram(t):
    d = tempfile.mkdtemp()
    t.addCleanup(shutil.rmtree, d, True)
    return d


def owner_first(tc, m):
    """The owner's servers lead their lists (tunnels, OpenVPN entry, own.order) and none is lost; every tunnel has its carried server."""
    by = {s['id']: s for s in m['servers']}
    for sid in OWNER_WG:
        tc.assertIn(sid, by, 'an owner server is never removed')
    for t in m['tunnels']:
        lst = t.get('servers') or []
        tc.assertTrue(lst, 'a tunnel never loses every server')
        tc.assertIn(t['active'], lst + list(t.get('other') or []), 'the carried server stays in its tunnel')
        own = [i for i in lst if not AP.is_auto(by.get(i))]
        tc.assertEqual(lst[:len(own)], own, 'the owner servers first')
    for e in ov_import.ov_entries(m):
        srv = e['servers']
        own = [h for h in srv if not AP.is_auto(h)]
        tc.assertEqual(srv[:len(own)], own, 'the owner OpenVPN hosts first')
        tc.assertTrue(0 <= e['active'] < len(srv))
    tc.assertEqual([h['id'] for h in m['openvpn'][0]['servers'] if not AP.is_auto(h)], list(OWNER_OV))


def ident(m):
    """What must survive a boot: every server with its id, name, station, port, key, origin, area, city, identity, usable."""
    keys = ('id', 'name', 'host', 'port', 'pub', 'origin', 'ap', 'city', 'identity', 'usable', 'proto', 'x509')
    wg = [tuple(s.get(k) for k in keys) for s in m['servers']]
    ov = [tuple(h.get(k) for k in keys) for e in ov_import.ov_entries(m) for h in e['servers']]
    return wg, ov, [(t['id'], t['servers'], t.get('other'), t['active']) for t in m['tunnels']], m.get('own')


class Twin(unittest.TestCase):
    maxDiff = None

    def lua_same(self, conf_lua, ram_lua, root_lua, drv):
        """The Lua twin replays every step of drv on its own copy: the same answers, the same said lines, the same copy on flash."""
        if not LUA:
            return None
        lu = NP.lua({'op': 'app', 'conf': conf_lua, 'ram': ram_lua, 'root': root_lua, 'steps': drv.steps})
        self.assertEqual(codes_said(lu['said']), codes_said(drv.said))
        self.assertEqual([ln.split(' ', 1)[1:] for ln in lu['said']], [ln.split(' ', 1)[1:] for ln in drv.said], 'the same fields')
        self.assertEqual(len(lu['res']), len(drv.res))
        for i, (x, y) in enumerate(zip(lu['res'], drv.res)):
            self.assertEqual(norm(x['calls']), norm(y['calls']), 'step %d calls' % i)
            self.assertEqual(norm(x['r']), norm(y['r']), 'step %d answer' % i)
        self.assertEqual(norm(ov_exec.read_json(os.path.join(conf_lua, 'model.json'))), norm(drv.model()), 'the copy on flash')
        return lu


class A_PersistBoot(Twin):
    def test_sl_a_fill_flash_boot_identical(self):
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        r = d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        m1 = d.model()
        self.assertEqual(AP.counts(m1), {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3})
        self.assertEqual(d.writes, [(100, 'model.json')], 'ONE durable write of the copy on flash; the state is RAM')
        self.assertTrue(r['calls'])
        self.assertTrue(all(c[c.index('--interface') + 1] == 'if!ovo1' for c in r['calls']), 'never direct')
        owner_first(self, m1)
        # a death: the dead memory (RAM) + the replacement on flash
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        d.step({'op': 'autopool', 'now': 1000, 'egress': True, 'resp': resp(), 'bg': True,
                'files': {'ctl.json': {'warm': {'fail': {wg['id']: 900}, 'ok': {wg['id']: 500}}}}})
        m2 = d.model()
        self.assertNotIn(wg['id'], [x['id'] for x in m2['servers']])
        st = ov_exec.read_json(os.path.join(ram, AP.FILE))
        self.assertEqual(list(st['dead']), ['wg:' + wg['name']])
        self.assertFalse(os.path.exists(os.path.join(conf, AP.FILE)), 'the auto-pool state is RAM only (no flash wear)')
        # THE BOOT: a new daemon, the RAM lost, the uptime clock from 0
        ram2 = boot_ram(self)
        d2 = Drv(conf, ram2, root)
        self.assertEqual(ident(d2.a.model()), ident(m2), 'the list after the boot = the list before (ids, keys, stations, marks)')
        self.assertEqual(d2.a.model(), m2)
        self.assertEqual(ov_exec.read_json(os.path.join(ram2, AP.FILE)), None, 'the RAM state is gone with the boot (the dead memory: own.apdead)')
        # the first run after the boot (before the VPN is up: nothing at all; then the refresh: the city is full, nothing changes)
        t0 = d2.step({'op': 'tick', 'now': 20})
        self.assertTrue(t0['r'], 'due at once after a boot')
        self.assertTrue(d2.spawned())
        b0 = d2.step({'op': 'autopool', 'now': 21, 'bg': True, 'resp': resp()})
        self.assertEqual(b0['calls'], [], 'no VPN yet after the boot: not one request (never direct)')
        b1 = d2.step({'op': 'autopool', 'now': 300, 'egress': True, 'resp': resp(), 'bg': True})
        self.assertTrue(b1['calls'])
        self.assertEqual(d2.model(), m2, 'the run after the boot changes nothing (no extra flash write)')
        self.assertEqual(d2.writes, [])
        self.assertNotIn(wg['name'], [x.get('name') for x in d2.model()['servers']], 'a full city takes no dead server back')
        if LUA:
            conf2, ram_l, root2 = new_dirs(self, NP.model())
            self.lua_same(conf2, ram_l, root2, d)
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': boot_ram(self)})
            self.assertEqual(norm(lb['model']), norm(m2), 'the Lua daemon reads the same list after the boot')
            self.assertEqual(norm(lb['said']), {}, 'nothing said: no leftover, nothing torn')
            self.lua_same(conf2, boot_ram(self), root2, d2)

    def test_sl_a_dead_memory_survives_a_boot(self):
        """SL-A2 fixed (autopool-low; was LOW «the dead memory is RAM»): the 24 h dead memory rides on the write of the copy (own.apdead
        {proto:name: wall s}) - a boot keeps it: the dead server NordVPN still offers is NOT taken again after the boot; after DEAD_KEEP
        (wall) it may come back. No extra flash write: the mark is written with the removal of the dead server."""
        conf, ram, root = new_dirs(self, NP.model(), {'autopool_max': 11})
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        m1 = d.model()
        self.assertEqual(AP.counts(m1)['wg:UA/kyiv'], 11, 'every Kyiv server of the list but the owner one')
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        d.step({'op': 'autopool', 'now': 1000, 'egress': True, 'resp': resp(), 'bg': True,
                'files': {'ctl.json': {'warm': {'fail': {wg['id']: 900}}}}})
        self.assertEqual(AP.counts(d.model())['wg:UA/kyiv'], 10, 'no other Kyiv server to take: the dead one is NOT taken again')
        self.assertEqual(d.model()['own'][AP.DEAD_KEY], {'wg:' + wg['name']: 1800000000}, 'the mark in the copy (wall s)')
        self.assertEqual(d.writes, [(100, 'model.json'), (1000, 'model.json')], 'the mark rides on the removal write: no write of its own')
        d.step({'op': 'autopool', 'now': 50000, 'egress': True, 'resp': resp(), 'bg': True})
        self.assertEqual(AP.counts(d.model())['wg:UA/kyiv'], 10, 'not again within 24 h (dead memory)')
        if LUA:  # the Lua twin before the boot (the same flash directory is used by the boot below)
            conf2, ram_l, root2 = new_dirs(self, NP.model(), {'autopool_max': 11})
            self.lua_same(conf2, ram_l, root2, d)
        d2 = Drv(conf, boot_ram(self), root)
        d2.step({'op': 'autopool', 'now': 50, 'egress': True, 'resp': resp(), 'bg': True, 'wall': 1800000000 + 49000})
        self.assertNotIn(wg['name'], [x.get('name') for x in d2.model()['servers']], 'SL-A2 fixed: the boot keeps the dead memory')
        self.assertEqual(d2.writes, [], 'the run after the boot writes nothing')
        # 24 h later (both clocks moved): the mark expired - the server may come back; the expired mark leaves with that write
        d2.step({'op': 'autopool', 'now': 40000, 'egress': True, 'resp': resp(), 'bg': True, 'wall': 1800000000 + 89000})
        back = [x for x in d2.model()['servers'] if x.get('name') == wg['name']]
        self.assertEqual(len(back), 1, 'after DEAD_KEEP the server may be taken again')
        self.assertNotEqual(back[0]['id'], wg['id'], 'a new id: the controller memory of the old one never applies')
        self.assertNotIn(AP.DEAD_KEY, d2.model()['own'], 'the expired mark is gone (the list never grows)')
        self.assertEqual(len(d2.writes), 1)
        if LUA:
            self.lua_same(conf2, boot_ram(self), root2, d2)

    def test_sl_a_dead_memory_wrong_wall_clock(self):
        """A wall clock behind the mark (a boot before NTP) or past DEAD_KEEP: the mark is ignored (the old behaviour), never a crash;
        the RAM mark wins. Both twins."""
        m = ov_import.upgrade(NP.model())
        m['own'][AP.DEAD_KEY] = {'wg:ua1.nordvpn.com': 1800000000, 'udp:ua2.nordvpn.com': 'x'}
        if LUA:
            NP.Base.unit(self, [('ov_autopool', 'dead_mem', [{}, 10, m, 1800000000 + 5]),
                                ('ov_autopool', 'dead_mem', [{}, 10, m, 1700000000]),
                                ('ov_autopool', 'dead_mem', [{}, 10, m, 1800000000 + AP.DEAD_KEEP]),
                                ('ov_autopool', 'dead_mem', [{'dead': {'wg:ua1.nordvpn.com': 7}}, 10, m, 1800000000 + 5])])
        self.assertEqual(AP.dead_mem({}, 10, m, 1800000000 + 5), {'wg:ua1.nordvpn.com': 5})
        self.assertEqual(AP.dead_mem({}, 10, m, 1700000000), {})
        self.assertEqual(AP.dead_mem({}, 10, m, 1800000000 + AP.DEAD_KEEP), {})
        self.assertEqual(AP.dead_mem({'dead': {'wg:ua1.nordvpn.com': 7}}, 10, m, 1800000000 + 5), {'wg:ua1.nordvpn.com': 7})
        x = copy.deepcopy(m)
        AP.dead_keep(x, {}, 10, 1800000000)
        self.assertNotIn(AP.DEAD_KEY, x['own'], 'an empty memory = no key')


class G_Cap(Twin):
    """SL-G (autopool-low): a lowered autopool_max trims the filled lists at the next tick - the carried ones and the most recently good
    kept, never an owner's server; with the API unreachable too (no network needed)."""

    def test_sl_g_lowered_cap_trims_at_once(self):
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        m1 = d.model()
        self.assertEqual(AP.counts(m1), {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3})
        ua = [x for x in m1['servers'] if x.get('ap') == 'UA/kyiv']
        good = ua[-1]  # the most loaded of the three, but the only one with a recent answer: it stays
        t = d.step({'op': 'tick', 'now': 200, 'set': {'autopool_max': 1},
                    'files': {'ctl.json': {'warm': {'ok': {good['id']: 190}, 'fail': {}}}}})
        self.assertTrue(t['r'] and d.spawned(), 'due at once (not at the 24 h refresh)')
        d.step({'op': 'autopool', 'now': 200, 'egress': True, 'resp': resp(), 'bg': True})
        m2 = d.model()
        self.assertEqual(AP.counts(m2), {'wg:UA/kyiv': 1, 'udp:UA/kyiv': 1, 'wg:DE/berlin': 1})
        self.assertEqual([x['id'] for x in m2['servers'] if x.get('ap') == 'UA/kyiv'], [good['id']], 'the recently good one kept')
        self.assertIn('trimmed=6', d.said[-1])
        owner_first(self, m2)
        self.assertEqual(len(d.writes), 2, 'one write for the trim')
        t2 = d.step({'op': 'tick', 'now': 300})
        self.assertFalse(t2['r'], 'trimmed: no further run')
        # the API unreachable: the cap still applies (local part)
        d.step({'op': 'tick', 'now': 400, 'set': {'autopool_max': 3}})
        d.step({'op': 'autopool', 'now': 400, 'egress': True, 'resp': resp(), 'bg': True})
        self.assertEqual(AP.counts(d.model()), {'wg:UA/kyiv': 3, 'udp:UA/kyiv': 3, 'wg:DE/berlin': 3})
        d.step({'op': 'tick', 'now': 500, 'set': {'autopool_max': 2}})
        self.assertTrue(d.spawned())
        d.step({'op': 'autopool', 'now': 500, 'egress': True, 'resp': {}, 'bg': True})
        self.assertEqual(AP.counts(d.model()), {'wg:UA/kyiv': 2, 'udp:UA/kyiv': 2, 'wg:DE/berlin': 2}, 'trimmed without the API')
        self.assertEqual(codes_said(d.said[-2:]), [C('OWN-AUTOPOOL-CHANGED'), C('OWN-AUTOPOOL-FAIL')])
        owner_first(self, d.model())
        if LUA:
            self.lua_same(*new_dirs(self, NP.model()), d)

    def test_sl_g_never_carried_never_owner(self):
        """over(): the carried auto server always stays (it only counts), an owner's server is never named; both twins alike."""
        m = ov_import.upgrade(NP.model())
        m, ad, _g, _w = AP.fill(m, {'key': 'UA/kyiv', 'cc': 'UA', 'city': 'kyiv', 'protos': ['wg']}, 'wg',
                                AP.offered(ov_proof.parse_list(NP.UA_LIST)[0], 'wg'), 3, {})
        self.assertEqual(len(ad), 3)
        t1 = next(t for t in m['tunnels'] if 's1' in (t.get('servers') or []))
        t1['active'] = ad[2]  # the auto server carries the tunnel now
        r = AP.over(m, 1, {'warm': {'ok': {ad[0]: 50}}}, {}, None)
        self.assertEqual(sorted(r), sorted([ad[0], ad[1]]), 'the carried one stays; the recently good one does not fit the cap of 1')
        self.assertEqual(AP.over(m, 3, {}, {}, None), [])
        self.assertEqual(AP.over(m, 0, {}, {}, None).count(ad[2]), 0)
        if LUA:
            NP.Base.unit(self, [('ov_autopool', 'over', [m, 1, {'warm': {'ok': {ad[0]: 50}}}, {}, None]),
                                ('ov_autopool', 'over', [m, 2, {}, {}, None])])


class B_PowerCut(Twin):
    def setUp(self):
        self.conf, self.ram, self.root = new_dirs(self, NP.model())
        self.d = Drv(self.conf, self.ram, self.root)
        self.d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        self.m1 = self.d.model()
        with open(os.path.join(self.conf, 'model.json'), 'rb') as f:
            self.raw1 = f.read()
        self.wg = next(x for x in self.m1['servers'] if x.get('ap') == 'UA/kyiv')
        self.files = {'ctl.json': {'warm': {'fail': {self.wg['id']: 900}}}}

    def test_sl_b_durable_order(self):
        """fsync of the temporary file BEFORE the rename, fsync of the directory after (UBIFS: never an empty model.json after a cut)."""
        seq = []
        real_fsync, real_replace = os.fsync, os.replace

        def fs(fd):
            seq.append('fsync')
            return real_fsync(fd)

        def rp(a, b):
            seq.append('replace:' + os.path.basename(b))
            return real_replace(a, b)
        with mock.patch.object(os, 'fsync', fs), mock.patch.object(os, 'replace', rp), \
                mock.patch.object(ov_exec, 'sync_dir', lambda d: seq.append('sync_dir')):
            self.d.step({'op': 'autopool', 'now': 1000, 'egress': True, 'resp': resp(), 'files': self.files, 'bg': True})
        i = seq.index('replace:model.json')
        self.assertEqual(seq[i - 1], 'fsync', seq)
        self.assertEqual(seq[i + 1], 'sync_dir', seq)

    def test_sl_b_cut_mid_write_previous_list(self):
        class Cut(BaseException):
            pass
        real = os.replace

        def cut(a, b):
            if os.path.basename(b) == 'model.json':
                raise Cut()  # the power goes: the temporary file is written, the rename never happens
            return real(a, b)
        with mock.patch.object(os, 'replace', cut):
            with self.assertRaises(Cut):
                self.d.step({'op': 'autopool', 'now': 1000, 'egress': True, 'resp': resp(), 'files': self.files, 'bg': True})
        pend = [n for n in os.listdir(self.conf) if n.endswith('.pending')]
        self.assertEqual(len(pend), 1, 'the whole temporary file is left by the cut')
        # a second, TORN temporary file (the cut in the middle of the bytes)
        with open(os.path.join(self.conf, '.model.json.4242.pending'), 'wb') as f:
            f.write(self.raw1[:len(self.raw1) // 3])
        self.assertFalse(os.path.exists(os.path.join(self.conf, 'model.json')), 'renamed to the duplicate, the new one never came')
        with open(os.path.join(self.conf, 'model.prev.json'), 'rb') as f:
            self.assertEqual(f.read(), self.raw1, 'the duplicate = the previous whole list (a rename, not a write)')
        old = 1_000_000_000
        for n in os.listdir(self.conf):
            if n.endswith('.pending'):
                os.utime(os.path.join(self.conf, n), (old, old))
        # the boot
        d2 = Drv(self.conf, boot_ram(self), self.root)
        self.assertEqual(d2.a.model(), self.m1, 'the previous whole list, never torn, never empty')
        names = d2.a.flash_sweep()
        self.assertEqual(len(names), 2)
        self.assertEqual(codes_said(d2.said), [C('OWN-MODEL-RESTORED'), C('OWN-FLASH-LEFTOVER')])
        self.assertIn('from=prev', d2.said[0])
        self.assertEqual([n for n in os.listdir(self.conf) if n.endswith('.pending')], [])
        owner_first(self, d2.a.model())
        # the change is made again by the next run (the death is seen again)
        d2.step({'op': 'autopool', 'now': 700, 'egress': True, 'resp': resp(), 'files': self.files, 'bg': True})
        m3 = d2.model()
        self.assertNotIn(self.wg['id'], [x['id'] for x in m3['servers']])
        self.assertEqual(AP.counts(m3), AP.counts(self.m1), 'replaced')
        owner_first(self, m3)
        if LUA:
            conf2, ram2, root2 = new_dirs(self, NP.model())
            lu0 = NP.lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2, 'steps': self.d.steps[:1]})
            self.assertEqual(norm(ov_exec.read_json(os.path.join(conf2, 'model.json'))), norm(self.m1))
            with open(os.path.join(conf2, 'model.json'), 'rb') as f:
                lraw = f.read()
            cut_l = lua_sl({'op': 'cut', 'conf': conf2, 'ram': ram2, 'root': root2, 'now': 1000, 'resp': resp(), 'files': self.files})
            self.assertFalse(cut_l['ok'])
            self.assertIn('power cut', cut_l['err'])
            self.assertFalse(os.path.exists(os.path.join(conf2, 'model.json')))
            with open(os.path.join(conf2, 'model.prev.json'), 'rb') as f:
                self.assertEqual(f.read(), lraw, 'Lua: the duplicate = the previous whole list')
            lp = [n for n in os.listdir(conf2) if n.endswith('.pending')]
            self.assertEqual(len(lp), 1, 'Lua: the whole temporary file is left')
            with open(os.path.join(conf2, '.model.json.4242.pending'), 'wb') as f:
                f.write(lraw[:len(lraw) // 3])
            for n in os.listdir(conf2):
                if n.endswith('.pending'):
                    os.utime(os.path.join(conf2, n), (old, old))
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': boot_ram(self)})
            self.assertEqual(norm(lb['model']), norm(self.m1), 'Lua: the previous whole list after the boot')
            self.assertEqual(len(lb['sweep']), 2)
            self.assertEqual(codes_said(lb['said']), [C('OWN-MODEL-RESTORED'), C('OWN-FLASH-LEFTOVER')])
            self.assertEqual(lu0['said'][0].split(' ')[0], C('OWN-AUTOPOOL-CHANGED'))


def ua_moved(text, name, ip):
    v = json.loads(text)
    for r in v:
        if r['hostname'] == name:
            r['station'] = ip
    return json.dumps(v)


def ua_rekey(text, name, key):
    v = json.loads(text)
    for r in v:
        if r['hostname'] == name:
            for t in r['technologies']:
                if t['identifier'] == 'wireguard_udp':
                    t['metadata'][0]['value'] = key
    return json.dumps(v)


def ua_without(text, *names):
    return json.dumps([r for r in json.loads(text) if r['hostname'] not in names])


class C_Changes(Twin):
    def filled(self):
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        return d

    def twin_from(self, d):
        """The Lua twin of drv d's whole history on a fresh copy."""
        if LUA:
            self.lua_same(*new_dirs(self, NP.model()), d)

    def test_sl_c_auto_moved_692(self):
        d = self.filled()
        m1 = d.model()
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        d.step({'op': 'autopool', 'now': 100000, 'egress': True, 'bg': True,
                'resp': resp(ua=ua_moved(NP.UA_LIST, wg['name'], '45.12.200.9'))})
        m2 = d.model()
        x = next(s for s in m2['servers'] if s['id'] == wg['id'])
        self.assertEqual((x['host'], x['pub'], x['origin']), ('45.12.200.9', wg['pub'], 'autopool'), 'updated in place, the same id')
        self.assertIn(C('OWN-SERVER-MOVED'), codes_said(d.said))
        self.assertEqual(AP.counts(m2), AP.counts(m1))
        owner_first(self, m2)
        self.twin_from(d)

    def test_sl_c_keys_690_owner_replaced_auto(self):
        d = self.filled()
        m1 = d.model()
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        ua = ua_rekey(ua_rekey(NP.UA_LIST, wg['name'], MF.K3), 'ua65.nordvpn.com', MF.K2)
        d.step({'op': 'autopool', 'now': 100000, 'egress': True, 'bg': True, 'resp': resp(ua=ua)})
        m2 = d.model()
        said = codes_said(d.said)
        self.assertEqual(said.count(C('OWN-SERVER-KEY-CHANGED')), 1, 'VPN-OWN-690 for the OWNER server only')
        s1 = m2['servers'][0]
        self.assertEqual((s1['id'], s1['usable'], s1['code']), ('s1', False, C('OWN-SERVER-KEY-CHANGED')),
                         'the owner server stays (first, not used until the next import)')
        self.assertNotIn(wg['id'], [x['id'] for x in m2['servers']], 'the auto server with the changed key left')
        self.assertEqual(AP.counts(m2)['wg:UA/kyiv'], 3, 'and was replaced')
        self.assertIn('gone=1', d.said[-1])
        owner_first(self, m2)
        self.twin_from(d)

    def test_sl_c_retired_from_the_list(self):
        d = self.filled()
        m1 = d.model()
        wg = next(x for x in m1['servers'] if x.get('ap') == 'UA/kyiv')
        oh = next(h for h in m1['openvpn'][0]['servers'] if AP.is_auto(h))
        # NordVPN retired: an auto WireGuard server, an auto OpenVPN host AND the owner's ua65 / ua68 (absent from the list)
        ua = ua_without(NP.UA_LIST, wg['name'], oh['name'], 'ua65.nordvpn.com', 'ua68.nordvpn.com')
        d.step({'op': 'autopool', 'now': 100000, 'egress': True, 'bg': True, 'resp': resp(ua=ua)})
        m2 = d.model()
        self.assertNotIn(wg['name'], [x.get('name') for x in m2['servers']])
        self.assertNotIn(oh['name'], [h.get('name') for h in m2['openvpn'][0]['servers']])
        self.assertEqual(AP.counts(m2), AP.counts(m1), 'replaced from the same city')
        self.assertEqual((m2['servers'][0]['id'], m2['servers'][0]['host'], m2['servers'][0]['usable']),
                         ('s1', m1['servers'][0]['host'], True), 'an owner server absent from the list is never removed or changed')
        self.assertEqual(m2['openvpn'][0]['servers'][0], m1['openvpn'][0]['servers'][0])
        self.assertIn('gone=2', d.said[-1])
        owner_first(self, m2)
        self.twin_from(d)

    def test_sl_c_pool_server_retired_681_survives_boot(self):
        m, _ = MF.imp(MF.FX)
        m = ov_import.upgrade(m)
        m['own']['rev'] = 3
        berlin = MF.city_list(MF.rec('de1561.nordvpn.com', '187.13.8.122', MF.K2))
        r = {'doh:api.nordvpn.com': MF.doh(MF.API_IP), 'countries': [0, MF.COUNTRIES], 'city:%d' % MF.BERLIN: berlin,
             'doh:de1273.nordvpn.com': MF.doh(nx=True), 'doh:berlin.de.wg.nordhold.net': MF.doh('187.13.9.9')}
        conf, ram, root = MF.dirs(self, m)
        py = MF.run_py(conf, ram, root, [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': r}])
        self.assertEqual(codes_said(py['said']), [C('OWN-SERVER-RETIRED')])
        pm = ov_exec.read_json(os.path.join(conf, 'model.json'))
        self.assertEqual(pm['servers'][0]['proof'], {'name': 'de1273.nordvpn.com', 'refused': 'retired'})
        # the boot: the refusal is on flash, the retired server is never asked again, the OpenVPN pair keeps the LAN
        a2 = ov_main.App(conf, boot_ram(self), out=lambda _l: None)
        self.assertEqual(a2.model(), pm)
        self.assertEqual(ov_proof.wanted(a2.model()), [])
        self.assertEqual(a2.model()['channels'][0]['members'], ['v1'])
        self.assertEqual(len(a2.model()['openvpn'][0]['servers']), 7, 'the OpenVPN hosts untouched')
        if LUA:
            conf2, ram2, root2 = MF.dirs(self, m)
            lu = MF.lua({'op': 'app', 'conf': conf2, 'ram': ram2, 'root': root2,
                         'steps': [{'op': 'prove', 'now': 100, 'egress': 99, 'resp': r}]})
            self.assertEqual(codes_said(lu['said']), [C('OWN-SERVER-RETIRED')])
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': boot_ram(self)})
            self.assertEqual(norm(lb['model']), norm(pm))


def churn(t, hours, settings=None, every=600, die=True, api=True):
    """A simulated daemon for `hours`: the tick every 60 s, `autopool-bg` run when spawned; die: an auto WireGuard server that is not
    carried dies (the background check) every `every` s; api False = the provider API unreachable. -> Drv"""
    conf, ram, root = new_dirs(t, NP.model(), settings)
    d = Drv(conf, ram, root)
    fail = {}
    nxt = every
    for now in range(60, hours * 3600 + 1, 60):
        files = None
        if die and now >= nxt:
            nxt += every
            m = d.model()
            busy = AP.carried(m)
            cand = [x for x in m['servers'] if AP.is_auto(x) and x['id'] not in busy and x['id'] not in fail]
            if cand:
                fail[cand[0]['id']] = now
                files = {'ctl.json': {'warm': {'fail': dict(fail), 'ok': {}}}}
        st = {'op': 'tick', 'now': now}
        if files:
            st['files'] = files
        d.step(st)
        if d.spawned():
            up = api(now) if callable(api) else api
            d.step({'op': 'autopool', 'now': now, 'egress': True, 'bg': True, 'resp': resp() if up else {}})
            owner_first(t, d.model())
    return d


def per_hour(writes, name='model.json'):
    out = {}
    for now, p in writes:
        if p == name:
            h = (now - 1) // 3600
            out[h] = out.get(h, 0) + 1
    return out


class D_Internet(Twin):
    def test_sl_d_churn_keeps_every_tunnel_carried(self):
        d = churn(self, 6)
        self.assertTrue(any(x['r'] for x in d.res if isinstance(x['r'], bool)))
        m = d.model()
        owner_first(self, m)
        self.assertEqual([s['id'] for s in m['servers'][:2]], list(OWNER_WG))
        if LUA:
            self.lua_same(*new_dirs(self, NP.model()), d)

    def walk(self, spec):
        r = S.Run(spec)
        r.run()
        bad = S.judge(r)
        dark = max([c for _t, c in S.outages(r)] or [0])
        direct = [p for p in r.problems if p[0] == 'I-NODIRECT']
        carried_end = r.timeline[-1][2]
        return r, bad, dark, direct, carried_end

    def test_sl_d_walk_all_auto_dead_owner_carries(self):
        """s1, s2 = the owner's servers; s3..s5 = the auto-pool's at the END; the carrier stands on s3 (auto). Every auto server dies,
        the auto-pool takes two of them away (gone, not the carried one) and adds two new ones (add)."""
        spec = {'seed': 'SL-D1', 'n': 5, 'm': 2, 'ticks': 1500, 'bridge': 'on', 'carrier': 't1', 'start': 2, 'test': 'on',
                'events': [[60, 'wg_dead', 's3'], [60, 'wg_dead', 's4'], [60, 'wg_dead', 's5'],
                           [660, 'gone', 's4'], [660, 'gone', 's5'], [661, 'add', 's6'], [661, 'add', 's7']]}
        r, bad, dark, direct, end = self.walk(spec)
        self.assertEqual(direct, [], 'never direct')
        self.assertEqual(bad, [], [(x['rule'], x['msg']) for x in bad][:5])
        self.assertTrue(end, 'the LAN is carried at the end')
        self.assertLessEqual(dark, S.OUTAGE_MAX + S.OUTAGE_SLACK)
        self.__class__.dark_d1 = dark

    def test_sl_d_walk_all_owner_dead_auto_carries(self):
        spec = {'seed': 'SL-D2', 'n': 5, 'm': 2, 'ticks': 1500, 'bridge': 'on', 'carrier': 't1', 'start': 0, 'test': 'on',
                'events': [[60, 'wg_dead', 's1'], [60, 'wg_dead', 's2'], [400, 'wg_dead', 's3'], [1000, 'gone', 's3']]}
        r, bad, dark, direct, end = self.walk(spec)
        self.assertEqual(direct, [])
        self.assertEqual(bad, [], [(x['rule'], x['msg']) for x in bad][:5])
        self.assertTrue(end)
        self.assertLessEqual(dark, S.OUTAGE_MAX + S.OUTAGE_SLACK)
        tun = [x for x in r.timeline if x[1] == 't1' and x[2]]
        self.assertTrue(tun, 'an auto server carried the WireGuard member')

    def test_sl_d_walk_every_wireguard_dead_openvpn_then_new_auto(self):
        spec = {'seed': 'SL-D3', 'n': 4, 'm': 2, 'ticks': 1800, 'bridge': 'on', 'carrier': 't1', 'start': 2, 'test': 'on',
                'events': [[60, 'wg_all', 'dead'], [700, 'gone', 's4'], [701, 'add', 's5'], [701, 'add', 's6']]}
        r, bad, dark, direct, end = self.walk(spec)
        self.assertEqual(direct, [])
        self.assertEqual(bad, [], [(x['rule'], x['msg']) for x in bad][:5])
        self.assertTrue(end)
        self.assertTrue(any(x[1] == 'v1' and x[2] for x in r.timeline), 'the OpenVPN member carried while every WireGuard one was dead')
        self.assertLessEqual(dark, S.OUTAGE_MAX + S.OUTAGE_SLACK)


class E_Wear(Twin):
    def test_sl_e_normal_24h(self):
        d = churn(self, 25, die=False)
        ph = per_hour(d.writes)
        self.assertEqual(sum(ph.values()), 1, 'one write of the copy in 25 h (the fill); the 24 h refresh changes nothing')
        self.assertEqual(sorted(set(p for _n, p in d.writes)), ['model.json'], 'nothing else of the auto-pool on flash')
        runs = sum(1 for s in d.steps if s['op'] == 'autopool')
        self.assertEqual(runs, 2, 'the first fill + the 24 h refresh')
        self.__class__.normal = (sum(ph.values()), runs)

    def test_sl_e_churn_24h(self):
        d = churn(self, 24)
        ph = per_hour(d.writes)
        mx = max(ph.values())
        self.assertLessEqual(mx, 3600 // AP.KICK_GAP, 'at most one write per KICK_GAP (10 min) under churn')
        tot = sum(ph.values())
        rev = d.model()['own']['rev'] - 3
        self.assertEqual(rev, tot, 'every write of the copy raises own.rev once (the Lua twin: the same rev = the same writes)')
        self.__class__.churn = (mx, tot, AP.counts(d.model()))
        if LUA:
            self.lua_same(*new_dirs(self, NP.model()), d)


class F_ApiDown(Twin):
    def test_sl_f_three_days_without_the_api(self):
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 60, 'egress': True, 'resp': resp(), 'bg': True})
        m1 = d.model()
        n0 = len(d.said)
        runs = []
        for now in range(120, 3 * 86400, 60):
            d.step({'op': 'tick', 'now': now})
            if d.spawned():
                runs.append(now)
                x = d.step({'op': 'autopool', 'now': now, 'egress': True, 'bg': True, 'resp': {}})
                for c in x['calls']:
                    self.assertEqual(c[c.index('--interface') + 1], 'if!ovo1', 'only through our tunnel')
        self.assertEqual(d.model(), m1, 'the stored list keeps working, nothing removed')
        self.assertEqual(d.writes, [(60, 'model.json')], 'no flash write while the API is gone')
        self.assertEqual(codes_said(d.said[n0:]), [C('OWN-AUTOPOOL-FAIL')], 'said once per streak')
        self.assertEqual(runs[0], 60 + AP.SETTINGS['autopool_every'], 'the API is first asked at the 24 h refresh')
        self.assertEqual(sorted(set(b - a for a, b in zip(runs, runs[1:]))), [AP.FAIL_GAP], 'then a retry every FAIL_GAP (15 min)')
        # the API back: refreshed again
        d.step({'op': 'autopool', 'now': 3 * 86400 + 60, 'egress': True, 'bg': True, 'resp': resp()})
        self.assertEqual(AP.counts(d.model()), AP.counts(m1))
        self.__class__.runs = len(runs)

    def test_sl_f_dead_auto_server_while_the_api_is_gone(self):
        """SL-F2 fixed (autopool-low): with the API unreachable a dead auto server leaves the walk list at once (the local part of the
        failed run; no replacement until the API answers) and the failing runs come every FAIL_GAP (15 min), not every KICK_GAP."""
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 60, 'egress': True, 'resp': resp(), 'bg': True})
        wg = next(x for x in d.model()['servers'] if x.get('ap') == 'UA/kyiv')
        d.step({'op': 'tick', 'now': 61, 'files': {'ctl.json': {'warm': {'fail': {wg['id']: 61}}}}})
        runs = []
        for now in range(120, 4 * 3600, 60):
            d.step({'op': 'tick', 'now': now})
            if d.spawned():
                runs.append(now)
                d.step({'op': 'autopool', 'now': now, 'egress': True, 'bg': True, 'resp': {}})
        self.assertNotIn(wg['id'], [x['id'] for x in d.model()['servers']], 'SL-F2: the dead auto server left while the API is gone')
        self.assertEqual(runs[0], 60 + AP.KICK_GAP, 'the death kicks the first run (the last run went well)')
        gaps = sorted(set(b - a for a, b in zip(runs, runs[1:])))
        self.assertEqual(gaps, [AP.FAIL_GAP], 'SL-F2: then a retry every 15 min, no 10 min kicks while failing')
        self.assertEqual(d.writes, [(60, 'model.json'), (runs[0], 'model.json')], 'one write: the removal (+ its dead mark)')
        self.assertEqual(AP.counts(d.model())['wg:UA/kyiv'], 2, 'no replacement until the API answers')
        self.assertEqual(codes_said(d.said), [C('OWN-AUTOPOOL-CHANGED'), C('OWN-AUTOPOOL-CHANGED'), C('OWN-AUTOPOOL-FAIL')],
                         'the removal said once, the failure once per streak')
        d.step({'op': 'autopool', 'now': 4 * 3600 + 60, 'egress': True, 'bg': True, 'resp': resp()})
        m3 = d.model()
        self.assertEqual(AP.counts(m3)['wg:UA/kyiv'], 3, 'the API back: replaced')
        self.assertNotIn(wg['name'], [x.get('name') for x in m3['servers']], 'never the dead one (dead memory)')
        owner_first(self, m3)
        if LUA:
            self.lua_same(*new_dirs(self, NP.model()), d)

    def test_sl_f_wear_churn_with_the_api_gone(self):
        """Wear bound with the API unreachable and an auto server dying every 10 min: at most 3600 / FAIL_GAP writes per hour."""
        d = churn(self, 6, api=lambda now: now < 1800)
        ph = per_hour(d.writes)
        self.assertLessEqual(max(ph.values()), 3600 // AP.KICK_GAP, ph)
        self.assertLessEqual(max(ph.get(h, 0) for h in range(1, 6)), 3600 // AP.FAIL_GAP + 1, ph)
        self.assertTrue(any(ph.get(h, 0) for h in range(1, 6)), 'the dead ones did leave while the API was gone')
        self.__class__.api_gone = ph


class R_Restore(Twin):
    """SL-R (owner 01.12 «доделай»: the list is never lost): the internal duplicate, then the stick copy (current, then its duplicate);
    no copy at all = the GL import as before; a copy with a masked value is never taken. Both twins (the Lua boot)."""

    def filled(self):
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 100, 'egress': True, 'resp': resp(), 'bg': True})
        return d, d.model()

    def stick(self, ram, cur, prev=None):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        os.makedirs(os.path.join(base, 'mirror'))
        for name, m in (('model.json', cur), ('model-prev.json', prev)):
            if m is not None:
                text = m if isinstance(m, str) else U.mirror_text(json.dumps(m))[0]
                Path(base, 'mirror', name).write_text(text, encoding='utf-8')
        ov_exec.write_json(os.path.join(ram, U.USB_MIRROR), {'base': base}, sync=False)
        return base

    def boot_both(self, conf, ram):
        said = []
        a = ov_main.App(conf, ram, out=said.append)
        return a, a.model(), said

    def test_sl_r_stick_copy_is_whole(self):
        """The cleaned stick copy keeps the WireGuard PUBLIC keys (owner 01.12): equal to the list, nothing masked."""
        _d, m = self.filled()
        text, hits = U.mirror_text(json.dumps(m))
        self.assertEqual(hits, [])
        self.assertNotIn('"***"', text)
        self.assertEqual(json.loads(text), m)

    def test_sl_r_both_internal_damaged_stick(self):
        d, m = self.filled()
        for name in ('model.json', 'model.prev.json'):
            Path(d.conf, name).write_text('{"servers": [', encoding='utf-8')
        ram = boot_ram(self)
        self.stick(ram, m)
        a, got, said = self.boot_both(d.conf, ram)
        self.assertEqual(got, m, 'restored from the stick copy')
        self.assertEqual(codes_said(said), [C('OWN-MODEL-RESTORED')])
        self.assertIn('from=stick', said[0])
        self.assertIn('was=damaged', said[0])
        self.assertEqual(d.model(), m, 'written back to model.json')
        self.assertEqual(a.model(), m)
        self.assertEqual(len(said), 1, 'said once')
        if LUA:
            conf2, ram2, _r = new_dirs(self, NP.model())
            for name in ('model.json', 'model.prev.json'):
                Path(conf2, name).write_text('{"servers": [', encoding='utf-8')
            self.stick(ram2, m)
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': ram2})
            self.assertEqual(norm(lb['model']), norm(m))
            self.assertEqual(codes_said(lb['said']), [C('OWN-MODEL-RESTORED')])

    def test_sl_r_stick_with_removed_servers(self):
        """Review 01.12 HIGH: own.removed[].key ('wg:<pub>', 'ovpn:<ip>:<port>:<proto>', 'lane:<set>') is no secret - the stick copy of a
        list where the owner removed servers / a lane is whole and restores (both twins: the cleaning, the guard and the restore)."""
        d, m = self.filled()
        m['own']['removed'] = [{'key': 'wg:' + m['servers'][-1]['pub'], 'proto': 'wg', 'host': '187.40.16.9', 'port': 51820,
                                'name': 'ua99.nordvpn.com'},
                               {'key': 'ovpn:187.40.16.10:1194:udp', 'proto': 'udp', 'host': '187.40.16.10', 'port': 1194},
                               {'key': 'lane:hs_lane_b', 'proto': 'lane', 'line': 'c2', 'n': 2, 'name': 'B'}]
        text, hits = U.mirror_text(json.dumps(m))
        self.assertEqual(hits, [])
        self.assertEqual(json.loads(text), m, 'nothing masked')
        self.assertEqual(U.sanitize({'key': 'wg:abc'}), {'key': '***'}, 'anything else under key stays masked')
        for name in ('model.json', 'model.prev.json'):
            Path(d.conf, name).write_text('{"servers": [', encoding='utf-8')
        ram = boot_ram(self)
        self.stick(ram, m)
        _a, got, said = self.boot_both(d.conf, ram)
        self.assertEqual(got, m, 'restored with its own.removed')
        self.assertIn('from=stick', said[0])
        if LUA:
            lu = NP.lua({'op': 'unit', 'steps': [{'m': 'ov_usb', 'f': 'sanitize', 'n': 1, 'a': [m]},
                                                 {'m': 'ov_usb', 'f': 'secret_hits', 'n': 1, 'a': [text]},
                                                 {'m': 'ov_usb', 'f': 'sanitize', 'n': 1, 'a': [{'key': 'wg:abc'}]}]})['r']
            self.assertEqual(norm(lu[0]), norm(m), 'Lua: nothing masked')
            self.assertEqual(norm(lu[1]), {}, 'Lua: the guard passes')
            self.assertEqual(lu[2], {'key': '***'})
            conf2, ram2, _r = new_dirs(self, NP.model())
            for name in ('model.json', 'model.prev.json'):
                Path(conf2, name).write_text('{"servers": [', encoding='utf-8')
            self.stick(ram2, m)
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': ram2})
            self.assertEqual(norm(lb['model']), norm(m))
            self.assertIn('from=stick', lb['said'][0])

    def test_sl_r_stick_current_torn_takes_its_duplicate(self):
        d, m = self.filled()
        Path(d.conf, 'model.json').write_text('', encoding='utf-8')
        os.remove(os.path.join(d.conf, 'model.prev.json')) if os.path.exists(os.path.join(d.conf, 'model.prev.json')) else None
        ram = boot_ram(self)
        self.stick(ram, '{"servers": [', m)
        _a, got, said = self.boot_both(d.conf, ram)
        self.assertEqual(got, m)
        self.assertIn('from=stick-prev', said[0])
        if LUA:
            conf2, ram2, _r = new_dirs(self, NP.model())
            Path(conf2, 'model.json').write_text('', encoding='utf-8')
            self.stick(ram2, '{"servers": [', m)
            lb = lua_sl({'op': 'boot', 'conf': conf2, 'ram': ram2})
            self.assertEqual(norm(lb['model']), norm(m))
            self.assertIn('from=stick-prev', lb['said'][0])

    def test_sl_r_masked_copy_never_taken_no_stick_gl_import(self):
        d, m = self.filled()
        for name in ('model.json', 'model.prev.json'):
            Path(d.conf, name).write_text('{bad', encoding='utf-8')
        ram = boot_ram(self)
        bad = json.loads(json.dumps(m))
        bad['servers'][0]['pub'] = '***'
        self.stick(ram, json.dumps(bad) + '\n')
        _a, got, said = self.boot_both(d.conf, ram)
        self.assertIsNone(got, 'a masked copy is never taken')
        self.assertEqual(said, [])
        # no stick, nothing at all (a fresh module): None = the GL import as before, nothing said
        conf, ram3, _root = new_dirs(self, NP.model())
        os.remove(os.path.join(conf, 'model.json'))
        _a, got, said = self.boot_both(conf, ram3)
        self.assertIsNone(got)
        self.assertEqual(said, [])
        if LUA:
            lb = lua_sl({'op': 'boot', 'conf': conf, 'ram': boot_ram(self)})
            self.assertEqual(lb['model'], None)
            self.assertEqual(norm(lb['said']), {})

    def test_sl_r_save_rotates_by_rename(self):
        """save_model: the whole current is RENAMED to the duplicate (no second write of the content), a damaged current never is."""
        d, m = self.filled()
        self.assertEqual(d.writes, [(100, 'model.json')], 'one content write per save')
        prev = ov_exec.read_json(os.path.join(d.conf, 'model.prev.json'))
        self.assertEqual([s['id'] for s in prev['servers']], list(OWNER_WG), 'the duplicate = the one before (no auto server yet)')
        Path(d.conf, 'model.json').write_text('{bad', encoding='utf-8')
        d.a.save_model(m)
        self.assertEqual(ov_exec.read_json(os.path.join(d.conf, 'model.prev.json')), prev, 'a damaged current is never the duplicate')
        self.assertEqual(d.model(), m)


class H_NoGrowth(Twin):
    def test_sl_h_1000_replacements_no_growth(self):
        """Owner 01.12 «список не должен расти, а только перезаписываться»: 1000 cycles (an auto server dies, is replaced) - the copy on
        flash stays ONE file of the same order of bytes, strictly <= autopool_max per area and protocol, the dead marks bounded."""
        conf, ram, root = new_dirs(self, NP.model())
        d = Drv(conf, ram, root)
        d.step({'op': 'autopool', 'now': 600, 'egress': True, 'resp': resp(), 'bg': True})
        size0 = os.path.getsize(os.path.join(conf, 'model.json'))
        fail, sizes = {}, []
        for c in range(1, 1001):
            now = 600 + c * AP.KICK_GAP
            m = d.model()
            busy = AP.carried(m)
            cand = [x for x in m['servers'] if AP.is_auto(x) and x['id'] not in busy and x['id'] not in fail]
            fail = {x: v for x, v in fail.items() if x in {s['id'] for s in m['servers']}}
            if cand:
                fail[cand[0]['id']] = now - 1
            d.step({'op': 'autopool', 'now': now, 'wall': 1800000000 + now, 'egress': True, 'resp': resp(), 'bg': True,
                    'files': {'ctl.json': {'warm': {'fail': dict(fail), 'ok': {}}}}})
            m = d.model()
            for k, v in AP.counts(m).items():
                self.assertLessEqual(v, 3, k)
            self.assertLessEqual(len(m['own'].get(AP.DEAD_KEY) or {}), AP.DEAD_MAX)
            sizes.append(os.path.getsize(os.path.join(conf, 'model.json')))
        self.assertEqual(sorted(n for n in os.listdir(conf) if 'model' in n), ['model.json', 'model.prev.json'],
                         'two files (the current + the duplicate), overwritten')
        self.assertLess(os.path.getsize(os.path.join(conf, 'model.prev.json')), size0 * 2)
        self.assertLess(max(sizes), size0 * 2, 'the same order of bytes (%d -> max %d)' % (size0, max(sizes)))
        self.assertLess(max(sizes[-100:]), max(sizes[100:200]) + 200, 'no growth over the cycles')
        self.__class__.sizes = (size0, min(sizes), max(sizes), sizes[-1])



if __name__ == '__main__':
    unittest.main()
