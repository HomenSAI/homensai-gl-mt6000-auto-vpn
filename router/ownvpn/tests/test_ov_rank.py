# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-73: the learned speed table (owner 24.11 21:20: «медленные сервера опускать вниз, быстрые поднимать вверх,
после каждого сбоя таблицу обновлять»). After every judged server attempt ov_ctl.after moves the server's score (seconds to the
first handshake, a failure = RANK_FAIL_S, moving average); walk_pick with server_order 'fastest' takes the candidates fast first,
never measured in the middle, slow last; 'list' keeps the GL list order. Python is the reference; the Lua twin must order alike."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
import ov_ctl  # noqa: E402

LUA = shutil.which('lua5.1')

# the stand walk of 24.11: s1..s6 answered in 5-10 s, s7..s10 stayed silent (failures)
STEPS = [('s1', True, 10.2), ('s3', True, 5.3), ('s4', True, 10.2), ('s5', True, 10.3), ('s6', True, 10.2),
         ('s7', False, None), ('s8', False, None), ('s9', False, None), ('s10', False, None), ('s2', True, 3.1)]
CANDS = ['s1', 's2', 's3', 's4', 's5', 's6', 's7', 's8', 's9', 's10', 's11']


def py_run():
    st = {}
    for sid, ok, secs in STEPS:
        st = ov_ctl.after(st, {'do': 'server', 'tunnel': 't1', 'server': sid, 'hs_s': secs}, ok, 1000)
    return st.get('rank'), ov_ctl.rank_order(st, CANDS)


LUA_SCRIPT = r'''
package.path=arg[1]..'/?.lua;'..package.path
local C=require('ov_ctl')
local json=require('cjson')
local steps=json.decode(arg[2])
local st={}
for _,x in ipairs(steps) do
  local secs=x[3]
  if secs==json.null then secs=nil end
  st=C.after(st,{['do']='server',tunnel='t1',server=x[1],hs_s=secs},x[2],1000)
end
io.write(json.encode({rank=st.rank,order=C.rank_order(st,json.decode(arg[3]))}))
'''


class Rank(unittest.TestCase):
    def test_fast_up_slow_down(self):
        rank, order = py_run()
        self.assertEqual(order[:4], ['s2', 's3', 's11', 's1'])  # 3.1 s, 5.3 s, never measured (8 s), then the 10.x s ones
        self.assertEqual(order[-4:], ['s7', 's8', 's9', 's10'])  # every failure sinks to the bottom
        self.assertLess(order.index('s11'), order.index('s7'))  # never measured: before the proven slow ones
        self.assertEqual(rank['s7'], [0, 1, ov_ctl.RANK_FAIL_S])

    def test_a_slow_server_climbs_back(self):
        st = {}
        for ok, secs in ((False, None), (False, None), (True, 2.0), (True, 2.0), (True, 2.0)):
            st = ov_ctl.after(st, {'do': 'server', 'tunnel': 't1', 'server': 'sX', 'hs_s': secs}, ok, 1000)
        self.assertLess(st['rank']['sX'][2], ov_ctl.RANK_UNKNOWN_S)  # three fast answers after two failures: above the unknown

    def test_list_order_untouched(self):
        st = {'rank': {'s9': [5, 0, 1.0]}}
        model = {'tunnels': [{'id': 't1', 'servers': ['s1', 's9'], 'active': 's1'}],
                 'servers': [{'id': 's1', 'host': '10.0.0.1', 'usable': True}, {'id': 's9', 'host': '10.0.0.9', 'usable': True}]}
        cfg = dict(ov_ctl.CFG, server_order='list')
        sid, _, _ = ov_ctl.walk_pick(model, ov_ctl._st(st), 't1', 1000, cfg, {}, [])
        self.assertEqual(sid, 's9')  # «по списку GL»: the next after the active one, the table never reorders

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_orders_alike(self):
        rank, order = py_run()
        r = subprocess.run([LUA, '-', str(LIBLUA), json.dumps([list(x) for x in STEPS]), json.dumps(CANDS)], input=LUA_SCRIPT,
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        got = json.loads(r.stdout)
        self.assertEqual(got['order'], order)
        self.assertEqual({k: [v[0], v[1], round(v[2], 2)] for k, v in got['rank'].items()}, rank)


if __name__ == '__main__':
    unittest.main()
