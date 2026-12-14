"""a13-137 C11 (Codex audit of -136, REVIEW-136-CODEX63 item 11): GL Auto's raw-reading cache of server_pick.measure was keyed by the
FIRST endpoint only - OpenVPN profile 1 (A, B) and profile 2 (A, C), only B answers (14 ms): profile 2 got alive=true, address B,
14 ms although B is not its address. The key is now the full ordered endpoint list. Python and the Lua twin (lua5.1 when present)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / 'files/usr/lib/homensai-vpn'
sys.path.insert(0, str(LIB))
import server_pick as S  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')
A, B, C = '203.0.113.1', '203.0.113.2', '203.0.113.3'
ROWS = [{'endpoints': [{'host': A, 'port': 1194}, {'host': B, 'port': 1194}]},
        {'endpoints': [{'host': A, 'port': 1194}, {'host': C, 'port': 1194}]},
        {'endpoints': [{'host': A, 'port': 1194}, {'host': B, 'port': 1194}]},   # the same list again: the cache is used
        {'endpoints': [{'host': B, 'port': 1194}, {'host': A, 'port': 1194}]}]   # another order = another reading
LUA_CODE = r"""
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local S=require('server_pick')
local rows=json.decode(io.read('*a'))
local calls=0
local io_={tcp=function(host,port) calls=calls+1;if host=='203.0.113.2' then return 14 end;error('refused') end}
local cache,out={},{}
for i,row in ipairs(rows) do
  local m=S.measure('openvpn',row,io_,nil,'ovpnclient1',nil,cache,false)
  out[i]={m.alive==true,m.latency_ms or json.null,m.address or json.null}
end
io.write(json.encode({out=out,calls=calls}),'\n')
"""


def py_run():
    calls = []

    def tcp(host, port, timeout, device):
        calls.append(host)
        if host == B:
            return 14
        raise OSError('refused')
    cache, out = {}, []
    for row in json.loads(json.dumps(ROWS)):
        m = S.measure('openvpn', row, {'tcp': tcp}, None, 'ovpnclient1', None, cache, False)
        out.append([m['alive'] is True, m['latency_ms'], m['address']])
    return {'out': out, 'calls': len(calls)}


class CacheKey(unittest.TestCase):
    def test_c11_profile_never_gets_another_profiles_result(self):
        r = py_run()
        self.assertEqual(r['out'][0], [True, 14, B])
        self.assertEqual(r['out'][1], [False, None, None])  # A and C are dead: never B's 14 ms
        self.assertEqual(r['out'][2], [True, 14, B])
        self.assertEqual(r['out'][3], [True, 14, B])
        calls = r['calls']
        r2 = py_run()
        self.assertEqual(r2['calls'], calls)
        if LUA:
            p = subprocess.run([LUA, '-e', LUA_CODE.replace('arg[1]', json.dumps(str(LIB / 'lua').replace('\\', '/')))],
                               input=json.dumps(ROWS), capture_output=True, text=True, encoding='utf-8', timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr[-1500:])
            got = json.loads(p.stdout.strip().splitlines()[-1])
            self.assertEqual(got['out'], r['out'])

    def test_c11_one_reading_per_endpoint_list(self):
        cache = {}
        n = []

        def tcp(host, port, timeout, device):
            n.append(host)
            raise OSError('refused')
        for _ in range(2):
            S.measure('openvpn', {'endpoints': [{'host': A, 'port': 1194}, {'host': C, 'port': 443}]}, {'tcp': tcp}, None, 'x', None, cache,
                      False)
        self.assertEqual(len(n), S.TCP_ATTEMPTS)  # the second call reads the cache
        self.assertEqual(len(cache), 1)


if __name__ == '__main__':
    unittest.main()
