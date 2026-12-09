"""CR-01 (docs/CODE-REVIEW-2026-11-10.md №1): the Lua monitor (Monitor:sample_wan, monitor.lua) and the Python agent
(agent.sample_wan_counters) give the same uplink_observation.state for the same WAN-zone interface rows: every link
up=false -> DOWN, any link up=true -> LINK-UP, otherwise (missing/non-boolean field, unreadable status, no WAN
interface) UNKNOWN. Missing data never becomes success and never DOWN without evidence. The Python half always runs;
the Lua half runs where lua5.1 exists (CI image homensai-vpn-python39:local)."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

LUA=shutil.which('lua5.1')
ROOT=Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'
DRIVER=Path(__file__).resolve().parent/'lua'/'uplink_parity_driver.lua'
sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('uplink_parity_agent',ROOT/'agent.py')
agent=importlib.util.module_from_spec(spec);spec.loader.exec_module(agent)

# (names, rows, raw, expected). No l3_device: neither runtime reads /sys counters, only the link state is compared.
CASES=[
    (['wan'],{'wan':{'up':False,'proto':'dhcp'}},{},'DOWN'),
    (['wan','wanb'],{'wan':{'up':False},'wanb':{'up':False,'proto':'pppoe'}},{},'DOWN'),
    (['wan'],{'wan':{'up':True,'proto':'dhcp'}},{},'LINK-UP'),
    (['wan','wanb'],{'wan':{'up':False},'wanb':{'up':True}},{},'LINK-UP'),
    (['wan','wanb'],{'wan':{'up':False}},{},'UNKNOWN'),
    (['wan'],{'wan':{'proto':'dhcp'}},{},'UNKNOWN'),
    (['wan'],{'wan':{'up':'false'}},{},'UNKNOWN'),
    (['wan'],{'wan':{'up':0}},{},'UNKNOWN'),
    (['wan'],{'wan':{'up':None}},{},'UNKNOWN'),
    (['wan'],{},{},'UNKNOWN'),
    (['wan'],{},{'wan':'not json'},'UNKNOWN'),
    ([],{},{},'UNKNOWN'),
    (['bad name'],{'bad name':{'up':False}},{},'UNKNOWN'),
    (['wan','wanb'],{'wan':{'up':False,'proto':'wgclient'},'wanb':{'up':False}},{},'DOWN'),
]


def python_state(names,rows,raw):
    def command(args,timeout=5):
        logical=args[2].split('.',2)[2]
        if logical in raw:return raw[logical].encode()
        if logical in rows:return json.dumps(rows[logical]).encode()
        raise subprocess.CalledProcessError(1,args)
    data={'wan_interfaces':list(names)}
    with patch.object(agent,'command',command):
        agent.sample_wan_counters(data,agent.Accounting(),1761825600.0)
    return data['uplink_observation']['state']


def lua_states():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'cases.json'
        path.write_text(json.dumps([{'names':n,'rows':r,'raw':w} for n,r,w,_ in CASES]),encoding='utf-8')
        env=dict(os.environ,HOMENSAI_TEST_RUNTIME='/tmp')
        out=subprocess.run([LUA,DRIVER.as_posix(),path.as_posix()],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=120,env=env)
    return json.loads(out.stdout.decode().strip().splitlines()[-1])


class UplinkStateParity(unittest.TestCase):
    def test_python_uplink_state_table(self):
        for names,rows,raw,expected in CASES:
            with self.subTest(names=names,rows=rows,raw=raw):
                self.assertEqual(python_state(names,rows,raw),expected)

    @unittest.skipUnless(LUA,'Lua 5.1 runtime absent; use homensai-vpn-python39:local')
    def test_lua_matches_python_for_every_case(self):
        states=lua_states()
        self.assertEqual(len(states),len(CASES))
        for (names,rows,raw,expected),state in zip(CASES,states):
            with self.subTest(names=names,rows=rows,raw=raw):
                self.assertEqual(state,python_state(names,rows,raw))
                self.assertEqual(state,expected)


if __name__=='__main__':
    unittest.main()
