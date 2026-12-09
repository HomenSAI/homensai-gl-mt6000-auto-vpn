-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- test_server_health.lua: lua/server_health.lua against router/tests/server_health_cases.json (written by
-- gen_server_health_cases.py from server_health.py): every result byte-equal as canonical JSON (= Python json.dumps sort_keys).
-- Also the file I/O helpers over a fake io, the evidence-code guard and the twin constants.
local here=((arg and arg[0]) or ''):match('^(.*)/[^/]*$') or '.'
local root=here..'/../..'
package.path=root..'/files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local H=require('server_health')
local NULL=canon.null

local f=assert(io.open(root..'/tests/server_health_cases.json','rb'));local text=f:read('*a');f:close()
local cases=canon.decode(text)
local passed,failed=0,0
local function check(cond,name)
  if cond then passed=passed+1 else failed=failed+1;print('FAIL: '..name) end
end
local function same(a,b,name)
  local ea,eb=canon.encode(a),canon.encode(b)
  if ea~=eb then print('  lua:    '..ea:sub(1,600));print('  python: '..eb:sub(1,600)) end
  check(ea==eb,name)
end
local function copy(v) return canon.decode(canon.encode(v)) end
local function arg_of(v) if v==NULL then return nil end;return v end

for _,c in ipairs(cases.k_of) do check(H.k_of(c['in'])==c.out,'k_of '..canon.encode(c['in'])) end
for _,c in ipairs(cases.times) do
  check(H.times_text(c.ev,'ru')==c.ru and H.times_text(c.ev,'en')==c.en,'times_text '..c.ev.count)
end
for _,c in ipairs(cases.ops) do
  local state=H.load(nil)
  local results=canon.array({})
  for _,op in ipairs(c.ops) do
    if op[1]=='fail' then
      local n;state,n=H.fail(state,op[2],op[3],op[4],op[5],op[6],op[7])
      results[#results+1]=n==nil and NULL or n
    else
      local changed,before;state,changed,before=H.ok(state,op[2],op[3],op[4],op[5],op[6])
      results[#results+1]=canon.array({changed,before})
    end
  end
  same(results,c.results,'ops results: '..c.name)
  same(state,c.state,'ops state: '..c.name)
  check(H.encode(state)==c.text,'ops file text: '..c.name)
end
for _,c in ipairs(cases.load) do same(H.load(c.text),c.state,'load '..c.text:sub(1,40)) end
for _,c in ipairs(cases.view) do
  local v=H.view(H.load(canon.encode(c.state)),arg_of(c.picked),c.now,arg_of(c.k),arg_of(c.allow))
  same(v,c.view,'view: '..c.name)
  -- owner 21.11.2026 ~22:08: every evidence item and every recommendation carries code + database code + numeric code + RU/EN decoding
  for _,t in ipairs(v.tunnels) do
    for _,item in ipairs(t.dead) do
      for _,x in ipairs({item,item.advice}) do
        check(H.CODES[x.code]~=nil and x.vpn==H.CODES[x.code][1] and x.number==H.CODES[x.code][2] and x.title_ru~='' and x.title_en~='','coded '..x.code)
      end
      check(#item.evidence>0,'a dead server has evidence: '..item.profile)
      for _,e in ipairs(item.evidence) do
        check(H.CODES[e.code]~=nil and e.vpn~=nil and e.number~=nil and e.say_ru~='' and e.say_en~='','evidence coded '..e.code)
      end
    end
  end
end
for _,c in ipairs(cases.telegram) do
  check(H.telegram_text(c.tunnel,c.item,arg_of(c.lang))==c.text,'telegram '..tostring(c.item.profile)..' '..tostring(arg_of(c.lang)))
end
for _,c in ipairs(cases.ovpn) do check(H.ovpn_code(c.text,arg_of(c.interface))==c.code,'ovpn '..c.code) end
for _,c in ipairs(cases.probe) do
  local kind,code,detail=H.probe_effect(arg_of(c.protocol),arg_of(c.verdict))
  if arg_of(c.effect)==nil then check(kind==nil,'probe '..tostring(arg_of(c.protocol))..' '..tostring(arg_of(c.verdict)))
  else check(kind==c.effect[1] and code==arg_of(c.effect[2]) and detail==c.effect[3],'probe '..tostring(arg_of(c.protocol))..' '..tostring(arg_of(c.verdict))) end
end
check(#cases.probe==40,'probe cases')  -- a12-70: + silent, loaded
-- a12-71 (regression of a12-70): rc 1 of the OpenVPN connect test is 'silent'; both names are the OVPN-SERVER-NO-CONNECT evidence
do
  local k1,c1,d1=H.probe_effect('openvpn','silent');local k2,c2,d2=H.probe_effect('openvpn','no-answer')
  check(k1=='fail' and c1==H.NO_CONNECT and d1=='20 s' and k2=='fail' and c2==H.NO_CONNECT and d2=='20 s','openvpn silent / no-answer: NO_CONNECT')
  check(H.probe_effect('openvpn','loaded')==nil,'openvpn loaded: no evidence')
end
-- a12-70: the reason text of the deciding line, and reason_text itself
for _,c in ipairs(cases.scan) do
  local code,reason=H.ovpn_scan(c.text,arg_of(c.interface))
  check(code==c.code and reason==c.reason,'scan '..c.code..' '..tostring(reason)..' ~= '..tostring(c.reason))
end
for _,c in ipairs(cases.reason) do check(H.reason_text(arg_of(c.line),c.code)==c.text,'reason '..tostring(arg_of(c.line))..' -> '..H.reason_text(arg_of(c.line),c.code)) end
-- a12-69: the evidence of a rolled back change (an OpenVPN tunnel that came up is no «did not connect»)
for _,c in ipairs(cases.change) do
  check(H.change_evidence(arg_of(c.protocol),arg_of(c.reason),arg_of(c.shook))==arg_of(c.code),'change '..tostring(arg_of(c.protocol))..' '..tostring(arg_of(c.reason))..' '..tostring(arg_of(c.shook)))
end
check(#cases.change==60,'change cases')
for _,r in ipairs({H.AUTH_FAILED,H.TLS_FAILED}) do  -- a12-70 NANO-A: an old log line never beats a tunnel that came up
  check(H.change_evidence('openvpn',r,true)==nil and H.change_evidence('openvpn',r,false)==r,'came up beats an old '..r)
end

-- every evidence kind is coded; the evidence codes are exactly the database area SRV (VPN-SRV-0NN / 005-010-0NN)
for _,code in ipairs(H.EVIDENCE) do
  local c=H.CODES[code]
  check(c~=nil and c[1]:match('^VPN%-SRV%-0%d%d$')~=nil and c[2]=='005-010-'..c[1]:sub(-3),'evidence code registered: '..code)
end

-- file I/O over a fake io: path, record_fail / record_ok / mark_notified / still_due, log lines with the database code
local files,logs={},{}
local fake={runtime='/tmp/rt',read=function(p) return files[p] end,write=function(p,t) files[p]=t;return true end,log=function(l) logs[#logs+1]=l end,
  exec=function(argv) return 0,'daemon.err openvpn(ovpnclient3)[9]: AUTH_FAILED' end}
check(H.path_of(fake)=='/tmp/rt/server-health.json','test runtime -> the runtime directory')
check(H.path_of({runtime='/var/run/homensai-vpn'})=='/etc/homensai-vpn/server-health.json','router runtime -> the flash directory')
check(H.path_of({runtime='/x',persist='/p'})=='/p/server-health.json','persist wins')
files['/tmp/rt/server-pick.json']=canon.encode(canon.object({tunnels=canon.array({canon.object({tunnel_id=4192,candidates=canon.array({canon.object({profile='10004_2067',alive=true,latency_ms=22})})})})}))
H.note_probe(fake,{tunnel_id=4192,protocol='wireguard'},'10004_2067','silent',1000)
H.note_probe(fake,{tunnel_id=4192,protocol='wireguard'},'10004_2067','neighbour',1001)  -- codes audit a12-70: no evidence
check(#H.read(fake).servers['4192:10004_2067'].streak==1,'a host held by our other channel is no failure')
H.note_probe(fake,{tunnel_id=4192,protocol='wireguard'},'10004_2067','silent',1001)
H.note_change_failed(fake,{tunnel_id=4192,protocol='wireguard',interface='wgclient2',line='10004_2067',wait=21},1002,false)
local st=H.read(fake)
local e=st.servers['4192:10004_2067']
check(e~=nil and #e.streak==3 and e.evidence['WG-SERVER-SILENT'].detail=='ping 22 ms' and e.evidence['WG-SERVER-HOST-SHARED']==nil and e.evidence['WG-SERVER-SILENT'].count==2 and e.evidence['WG-SERVER-NO-HANDSHAKE'].detail=='21 s','probe and change evidence recorded')
local dead_line=false
for _,l in ipairs(logs) do if l:find('VPN-SRV-070 (005-010-070) SERVER-FAILED-REPEATEDLY',1,true) then dead_line=true end end
check(dead_line,'the third failure logs SERVER-FAILED-REPEATEDLY with its codes')
H.note_change_failed(fake,{tunnel_id=4192,protocol='wireguard',interface='wgclient2',line='10004_2066'},1003,true)
check(H.read(fake).servers['4192:10004_2066']==nil,'a WireGuard change that shook hands is no evidence')
H.note_change_failed(fake,{tunnel_id=4193,protocol='openvpn',interface='ovpnclient3',line='40354_2039',wait=60},1004,false)
check(H.read(fake).servers['4193:40354_2039'].evidence['OVPN-SERVER-AUTH-FAILED'].count==1,'OpenVPN reason from the log')
check(H.still_due(fake,4192,'10004_2067',1005)==true,'notice due')
check(H.mark_notified(fake,4192,'10004_2067',1005)==true and H.still_due(fake,4192,'10004_2067',1006)==false and H.still_due(fake,4192,'10004_2067',1005+86400)==true,'once a day')
H.note_probe(fake,{tunnel_id=4192,protocol='wireguard'},'10004_2067','ok',1010)
local alive_line=false
for _,l in ipairs(logs) do if l:find('VPN-SRV-060 (005-010-060) SERVER-ALIVE-AGAIN',1,true) then alive_line=true end end
check(#H.read(fake).servers['4192:10004_2067'].streak==0 and alive_line,'a probe answer recovers the server and logs it')
-- the monitor stamp: a healthy channel's current server; not after a failure newer than the published block
local picked=canon.object({time=2000,tunnels=canon.array({canon.object({tunnel_id=4192,protocol='wireguard',interface='wgclient2',current='10004_2074'}),
  canon.object({tunnel_id=4193,protocol='openvpn',interface='ovpnclient3',current='40354_2039'})})})
H.note_change_failed(fake,{tunnel_id=4193,protocol='openvpn',interface='ovpnclient3',line='40354_2039'},2001,false)
H.monitor_ok(fake,picked,{{interface='wgclient2',code=NULL},{interface='ovpnclient3',code=NULL}},2002)
st=H.read(fake)
check(st.servers['4192:10004_2074'].last_ok==2002,'monitor stamps the current server of a healthy channel')
check(#st.servers['4193:40354_2039'].streak>0,'monitor does not stamp a server that failed after the published block')
files['/tmp/rt/server-pick-state.json']=canon.encode(canon.object({last=canon.object({['4192']=canon.object({time=2500})})}))
H.monitor_ok(fake,canon.object({time=2000,tunnels=canon.array({canon.object({tunnel_id=4192,protocol='wireguard',interface='wgclient2',current='10004_2080'})})}),{{interface='wgclient2',code=NULL}},2600)
check(H.read(fake).servers['4192:10004_2080']==nil,'Nano X1: no stamp after a verified change newer than the block')
files['/tmp/rt/server-pick-state.json']='{broken'
H.monitor_ok(fake,canon.object({time=3000,tunnels=canon.array({canon.object({tunnel_id=4192,protocol='wireguard',interface='wgclient2',current='10004_2081'})})}),{{interface='wgclient2',code=NULL}},3001)
check(H.read(fake).servers['4192:10004_2081']==nil,'Nano X1: unreadable change memory, no stamp')
local broken={runtime='/tmp/rt2',read=function() error('boom') end,write=function() error('boom') end}
check(H.record_fail(broken,1,'wireguard','10004_1',H.SILENT,5)==nil and H.record_ok(broken,1,'wireguard','10004_1',5)==false,'broken io: no raise')
H.note_probe(broken,{tunnel_id=1,protocol='wireguard'},'10004_1','silent',5);H.monitor_ok(broken,picked,{{interface='wgclient2',code=NULL}},5)
check(true,'broken io: helpers never raise')

-- Nano d2 D4: the remembered K drives the log lines; D5: a boolean is not a free_route level
local kf,kl={},{}
local kio={runtime='/tmp/k',read=function(p) return kf[p] end,write=function(p,t) kf[p]=t;return true end,log=function(l) kl[#kl+1]=l end}
check(H.remember_k(kio,5)==true and H.remember_k(kio,5)==false,'remember_k written only when it changes')
for i=0,3 do H.record_fail(kio,1,'wireguard','10004_1',H.SILENT,100+i) end
local dead_seen=false;for _,l in ipairs(kl) do if l:find('SERVER-FAILED-REPEATEDLY',1,true) then dead_seen=true end end
check(not dead_seen,'K=5: four failures are not dead')
H.record_fail(kio,1,'wireguard','10004_1',H.SILENT,200)
for _,l in ipairs(kl) do if l:find('SERVER-FAILED-REPEATEDLY',1,true) then dead_seen=true end end
check(dead_seen,'K=5: the fifth failure logs SERVER-FAILED-REPEATEDLY')
local ao=H.allow_other_of(canon.array({canon.object({lane_id=1,free_route=true}),canon.object({lane_id=2,free_route=1})}))
check(ao['1']==nil and ao['2']==true,'allow_other_of: boolean free_route ignored')

-- the owner setting through the Lua setup twin (setup.response_payload): whole 1..10, else RESPONSE-METRIC-INVALID
local oks,setup=pcall(require,'setup')
if oks then
  local main=setup.response_payload(canon.object({metric='icmp-1.1.1.1',dead_server_after=5}))
  check(main.dead_server_after=='5','setup: dead_server_after 5 saved as text')
  for _,bad in ipairs({0,11,true,'3',2.5}) do
    check(not pcall(setup.response_payload,canon.object({metric='icmp-1.1.1.1',dead_server_after=bad})),'setup refuses '..tostring(bad))
  end
  check(setup.ALLOWED.dead_server_after==true,'setup allowlist')
else check(false,'setup module loads: '..tostring(setup)) end

-- a12-70 codes audit (Nano 0a233079 X1): a streak of WG-SERVER-HOST-SHARED only starts again on load; a mixed one is kept
do
  local s=H.load([=[{"k":3,"servers":{"4192:10004_2068":{"evidence":{"WG-SERVER-HOST-SHARED":{"count":3,"detail":"","first":100,"last":300}},"last_fail":300,"last_ok":null,"notified":null,"profile":"10004_2068","protocol":"wireguard","streak":[100,200,300],"total":3,"tunnel_id":4192},"4192:10004_2067":{"evidence":{"WG-SERVER-HOST-SHARED":{"count":1,"detail":"","first":100,"last":100},"WG-SERVER-SILENT":{"count":2,"detail":"","first":200,"last":300}},"last_fail":300,"last_ok":null,"notified":null,"profile":"10004_2067","protocol":"wireguard","streak":[100,200,300],"total":3,"tunnel_id":4192}},"v":1}]=]).servers
  check(#s['4192:10004_2068'].streak==0 and s['4192:10004_2068'].evidence['WG-SERVER-HOST-SHARED'].count==3,'host-shared-only streak starts again, evidence kept')
  check(#s['4192:10004_2067'].streak==3,'a mixed streak is kept')
end

-- the suite wrapper (test_lua_fast_policy.LuaSuites) wants the marker 'tests OK' of a passing script
if failed>0 then print(string.format('test_server_health.lua: %d passed, %d failed',passed,failed));os.exit(1) end
print(string.format('test_server_health.lua: %d tests OK',passed))
