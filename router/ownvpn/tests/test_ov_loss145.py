# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-145 (owner 20.12.2026 «Да, разрешаю, делай уход при потерях 70 %»; MT3000 night matrix 144 loss70: 123-181 s without sites, the
tunnel kept alive by the odd ping / its traffic): a CARRIER through which the readiness map (ov_online) opened no site for ov_health.Q_SITE s
(every check of the run failed, the last one on the network) gives ONE failure signal per such run whatever q_switch says (VPN-OWN-522
why=sites -> ov_ctl.signal_target -> the normal server change; never a dead verdict, a bridge or «all dead»).
  ls1  ov_online: the run without a «yes» (nos / noyes): starts at the first miss, survives light misses and inconclusive checks (a13-150:
       and a site that opens now and then: at most 1 of ROW_SHARE tried in the run and in about every third check), ends with a «yes»; a new identity starts anew; stamp puts `noyes` on the probe only when the last check failed on the network
  ls2  ov_health.site_due: fires once per run at noyes >= Q_SITE on an answered carrier probe; not before, not on a spare, not on a lost
       probe (the next answered one fires), never twice for one run (a missing noyes in between included), again for a new run
  ls3  the Lua twins (ov_online + ov_health) give the same results on the same calls"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_health as H  # noqa: E402
import ov_online as OL  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
OK6 = {'ok': 4, 'net': 0, 'asked': 6}
PART = {'ok': 1, 'net': 5, 'asked': 6}
NONE = {'ok': 0, 'net': 6, 'asked': 6}
L_OK = {'ok': 1, 'net': 0, 'asked': 1}
L_MISS = {'ok': 0, 'net': 1, 'asked': 1}
L_DNS = {'ok': 0, 'net': 0, 'asked': 1, 'dns': 1}
TWO = {'ok': 2, 'net': 4, 'asked': 6}
P_DNS = {'ok': 1, 'net': 0, 'asked': 6, 'dns': 5}

# the map calls: (op, args...) - note(key, tid, sid, idn, kind, sites, rx10, at) / noyes(key, idn, now) / stamp(probes, idns, now)
MAP_OPS = [
    ['note', 't1', 't1', 's1', 'i1', 'full', OK6, None, 0], ['noyes', 't1', 'i1', 5],
    ['note', 't1', 't1', 's1', 'i1', 'light', L_MISS, None, 10], ['noyes', 't1', 'i1', 12],
    ['note', 't1', 't1', 's1', 'i1', 'full', PART, 5000, 11], ['noyes', 't1', 'i1', 25.04],
    ['note', 't1', 't1', 's1', 'i1', 'full', NONE, 5000, 20], ['noyes', 't1', 'i1', 40],
    ['stamp', {'t1': {'ok': True, 'rtt': 50}}, {'t1': 'i1'}, 40],
    ['note', 't1', 't1', 's1', 'i1', 'light', L_OK, None, 45], ['noyes', 't1', 'i1', 46],
    ['stamp', {'t1': {'ok': True, 'noyes': 3}}, {'t1': 'i1'}, 46],
    ['note', 't1', 't1', 's1', 'i1', 'light', L_MISS, None, 50], ['noyes', 't1', 'i1', 49], ['noyes', 't1', 'i1', 60],
    ['note', 't1', 't1', 's1', 'i1', 'light', L_DNS, None, 61], ['noyes', 't1', 'i1', 62],
    ['stamp', {'t1': {'ok': True}}, {'t1': 'i1'}, 62],
    ['noyes', 't1', 'i2', 60],
    ['note', 't1', 't1', 's2', 'i2', 'full', NONE, 0, 61], ['noyes', 't1', 'i2', 70],
    ['stamp', {'t1': {'ok': True}}, {'t1': 'i2'}, 75], ['stamp', {'t1': {'ok': True}}, {'t1': 'i2'}, 90],
]


def row(key, *checks):
    """one check every 7 s from 100, then the age of the row 1 s after each"""
    out = []
    for i, s in enumerate(checks):
        out += [['note', key, key, 's1', 'i1', 'full', s, None, 100 + 7 * i], ['noyes', key, 'i1', 101 + 7 * i]]
    return out


# a13-150: the share of the opened sites of the row (at most 1 of ROW_SHARE keeps it)
ROWS = {
    'heavy loss': (row('r1', NONE, NONE, PART, NONE, NONE, PART, NONE), [1, 8, 15, 22, 29, 36, 43]),  # 1 of 18, 2 of 36
    'a site of six on the first check': (row('r2', PART, NONE, NONE), [1, 8, 15]),
    'always the same site of six': (row('r3', *[PART] * 8), [1] * 8),  # the others are blocked on the way: never a run
    'two of six, then nothing': (row('r4', NONE, TWO, NONE, NONE), [1, 1, 15, 22]),  # 2 of 12 = too many; a13-153: 2 of 18 keep the whole row since the check with the two
    'one site of six is open to us, a miss now and then': (row('r8', NONE, PART, NONE, PART, PART, NONE, PART), [1, 8, 15, 8, 1, 8, 8]),  # Codex r6 S1; a13-153: only the last checks count, never a run of 30 s
    'half of the packets lost': (row('r5', PART, TWO, PART, NONE, TWO, PART), [1, 1, 1, 8, 1, 1]),
    'without an address = not tried': (row('r6', NONE, P_DNS), [1, 1]),  # 1 of 7 tried, not 1 of 12
    'a yes ends it with its counts': (row('r7', NONE, NONE, NONE, OK6, PART, NONE), [1, 8, 15, None, 1, 8]),
}
MAP_OPS += [op for name in sorted(ROWS) for op in ROWS[name][0]]


def run_map_py():
    m, c, out = OL.new(), OL.cfg({}), []
    for op in MAP_OPS:
        if op[0] == 'note':
            out.append(OL.note(m, *op[1:]))
        elif op[0] == 'noyes':
            out.append(OL.noyes(m, *op[1:]))
        else:
            out.append(OL.stamp(op[1], m, op[2], op[3], c))
    return out


def q_run(steps, name=None):
    """steps = [(now, carrier, ok, noyes)] on t1 -> [fire]"""
    memo, out = None, []
    for now, carrier, ok, ny in steps:
        memo, fire = H.site_due(memo, 't1', carrier, ok, ny, now)
        if fire and name == 'retry_back' and now < 160:
            memo = H.site_uncount(memo, 't1')
        out.append(fire)
    return out


def run(t0, n, carrier=True, ok=True, start=None, drift=0.0):
    """n ticks 2 s apart from t0; noyes = s since start (None before it / without start); drift = the rounding of the stamp"""
    return [(t0 + 2 * i, carrier, ok, (t0 + 2 * i - start + (drift if i % 2 else 0)) if start is not None and t0 + 2 * i >= start else None)
            for i in range(n)]


Q_CASES = {
    'carrier': run(0, 25, start=0),
    'spare': run(0, 25, carrier=False, start=0),
    'lost': run(0, 16, ok=False, start=0) + run(32, 3, start=0),
    'drift': run(0, 25, start=0, drift=0.1),
    'gap': run(0, 20, start=0) + run(40, 2) + run(44, 10, start=0),
    'again': run(0, 20, start=0) + run(40, 30, start=41),
    'none': run(0, 25),
    'retry': run(0, 100, start=0),
    'retry_back': run(0, 120, start=0),
}


class Map(unittest.TestCase):
    def test_ls1_row_without_yes(self):
        r = run_map_py()
        self.assertEqual(r[1], None)  # «yes» now
        self.assertEqual(r[3], 2.0)  # the row started at the light miss (10)
        self.assertEqual(r[5], 14.0)  # Codex 145 M2: a check where one site opened starts the run anew at its start (11)
        self.assertEqual(r[7], 30.0)  # a full failure keeps it (a13-153: the light miss before the one opened site belongs to it again)
        self.assertEqual(r[8]['t1'].get('noyes'), 30.0)  # the last check 20 s old: still recent
        self.assertEqual(r[10], None)  # a light «yes» ends it
        self.assertNotIn('noyes', r[11]['t1'])  # absent while «yes» (an old value is dropped)
        self.assertEqual(r[13], None)  # a clock before the row start: no value
        self.assertEqual(r[14], 10.0)
        self.assertEqual(r[16], 12.0)  # a DNS-only miss keeps the run ...
        self.assertNotIn('noyes', r[17]['t1'])  # ... but never puts noyes on the probe (the last check did not fail on the network)
        self.assertEqual(r[18], None)  # another identity: nothing measured yet
        self.assertEqual(r[20], 9.0)  # a new identity starts its own row
        self.assertEqual(r[21]['t1'].get('noyes'), 14.0)
        self.assertNotIn('noyes', r[22]['t1'])  # Codex 145 M2: the last check 29 s old (stalled) proves nothing new


    def test_ls1_share_of_the_row(self):
        r = run_map_py()
        i = len(r) - sum(len(ops) for ops, _w in ROWS.values())
        for name in sorted(ROWS):
            ops, want = ROWS[name]
            with self.subTest(name):
                self.assertEqual(r[i + 1:i + len(ops):2], want)
            i += len(ops)


class Quality(unittest.TestCase):
    def test_ls2_once_at_q_site(self):
        r = q_run(Q_CASES['carrier'])
        self.assertEqual([i for i, x in enumerate(r) if x], [H.Q_SITE // 2])  # tick 15 = noyes 30 s, not tick 14 (28 s)

    def test_ls2_not_on_spare_nor_without_run(self):
        self.assertFalse(any(q_run(Q_CASES['spare'])))
        self.assertFalse(any(q_run(Q_CASES['none'])))

    def test_ls2_lost_probe_then_next_answered(self):
        r = q_run(Q_CASES['lost'])
        self.assertEqual([i for i, x in enumerate(r) if x], [16])

    def test_ls2_never_twice_for_one_run(self):
        self.assertEqual(sum(q_run(Q_CASES['drift'])), 1)
        self.assertEqual(sum(q_run(Q_CASES['gap'])), 1)

    def test_ls2_bounded_retry(self):
        # Codex 145 H2: the controller may refuse the change - the same run signals again every SITE_RETRY s, at most SITE_TRIES times
        r = q_run(Q_CASES['retry'])
        self.assertEqual([i for i, x in enumerate(r) if x], [15, 45, 75])

    def test_ls2_memo_survives_json(self):
        # Codex 145 H1: the memo goes through health.json between ticks
        memo, fires = None, []
        for now, carrier, ok, ny in Q_CASES['carrier']:
            memo, f = H.site_due(json.loads(json.dumps(memo)), 't1', carrier, ok, ny, now)
            fires.append(f)
        self.assertEqual(sum(fires), 1)

    def test_ls2_try_given_back(self):
        # Codex 145 r2 H2: three attempts with nothing to change to (each given back) - the target appears: the signal still comes
        fires = q_run(Q_CASES['retry_back'], 'retry_back')  # the first three not issued (given back), the 4th issued
        self.assertEqual([i for i, x in enumerate(fires) if x], [15, 45, 75, 105])  # paced by SITE_RETRY; the 4th one is issued

    def test_ls2_saved_in_both_daemons(self):
        # Codex 145 H1 (r2 L): the memo is in the health.json save lists of both daemons
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertIn("for x in ('q', 'qs', 'tp', 'sig', 'sp', 'once', 'again', 'back'):", py)
        self.assertIn("for _,x in ipairs({'q','qs','tp','sig','sp','once','again','back'}) do", lua)

    def test_ls2_nonfinite(self):
        self.assertEqual(H.site_due({'t1': [float('nan'), 0, 1]}, 't1', True, True, 40, float('nan')), ({}, False))
        self.assertEqual(H.site_due(None, 't1', True, True, float('inf'), 100), ({}, False))

    def test_ls2_again_for_a_new_run(self):
        self.assertEqual(sum(q_run(Q_CASES['again'])), 2)


LUA_SRC = r"""
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local OL=require('ov_online')
local H=require('ov_health')
local raw=json.decode(io.read('*a'))
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function nn(v) if v==nil then return json.null end return v end
local m,c,maps=OL.new(),OL.cfg({}),{}
for _,op in ipairs(raw.map) do
  local a={}
  for i=2,#op do a[i-1]=strip(op[i]) end
  local r
  if op[1]=='note' then r=OL.note(m,a[1],a[2],a[3],a[4],a[5],a[6],a[7],a[8])
  elseif op[1]=='noyes' then r=OL.noyes(m,a[1],a[2],a[3])
  else r=OL.stamp(a[1],m,a[2],a[3],c) end
  maps[#maps+1]=nn(r)
end
local qs={}
for name,steps in pairs(raw.q) do
  local memo,out=nil,{}
  for _,st in ipairs(steps) do
    local fire
    memo,fire=H.site_due(memo,'t1',st[2],st[3],strip(st[4]),st[1])
    if fire and name=='retry_back' and st[1]<160 then memo=H.site_uncount(memo,'t1') end
    out[#out+1]=fire
  end
  qs[name]=out
end
io.write(json.encode({map=maps,q=qs}),'\n')
"""


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, (list, tuple)):
        return [norm(v) for v in x]
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


class Twin(unittest.TestCase):
    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_ls3_lua_twin(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.lua')
            with open(p, 'w') as f:
                f.write(LUA_SRC)
            r = subprocess.run([LUA, p, str(LIBLUA)], input=json.dumps({'map': MAP_OPS, 'q': Q_CASES}), capture_output=True,
                               text=True, encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        lua = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(norm(lua['map']), norm(run_map_py()))
        for k in Q_CASES:
            self.assertEqual(norm(lua['q'][k]), norm(q_run(Q_CASES[k], k)), k)


if __name__ == '__main__':
    unittest.main()
