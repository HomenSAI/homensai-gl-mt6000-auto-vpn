-- a12-70: the Lua twin of tests/test_server_pick_a1270.py (shared cases tests/server_pick_a1270_cases.json): txrx_verdict,
-- clock_trusted, probe_detail, the AUTH_FAILED memory sequence, account_sessions and account_text; plus the probe script bytes.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local S=require('server_pick')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../server_pick_a1270_cases.json'))
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end
local function same(a,e,path)
  path=path or '$'
  if e==NULL then if a~=nil and a~=NULL then error(path..': expected null, got '..t.show(a),0) end;return end
  if type(e)=='number' or canon.is_float(e) then
    if type(a)=='boolean' or canon.number(a)~=canon.number(e) then error(path..': expected '..tostring(canon.number(e))..', got '..t.show(a),0) end
    return
  end
  if type(e)~='table' then if a~=e then error(path..': expected '..t.show(e)..', got '..t.show(a),0) end;return end
  if type(a)~='table' or a==NULL then error(path..': expected a table, got '..t.show(a),0) end
  if canon.is_array(e) then
    if #a~=#e then error(path..': length '..#a..' ~= '..#e,0) end
    for i=1,#e do same(a[i],e[i],path..'['..i..']') end
    return
  end
  for k,v in pairs(e) do same(a[k],v,path..'.'..k) end
  for k,v in pairs(a) do if e[k]==nil and v~=NULL then error(path..': unexpected key '..tostring(k),0) end end
end
local function sample(v) if v==NULL or v==nil then return nil end;local o={};for k,x in pairs(v) do o[k]=plain(x) end;return o end

t.test('txrx_verdict',function() for _,c in ipairs(CASES.txrx) do t.eq(S.txrx_verdict(sample(c.before),sample(c.after)),c.expect,c.name) end end)
t.test('clock_trusted',function() for _,c in ipairs(CASES.clock) do t.eq(S.clock_trusted(plain(c.synced),plain(c.uptime)),c.expect) end end)
t.test('probe_detail',function() for _,c in ipairs(CASES.probe_detail) do t.eq(S.probe_detail(plain(c.text)),c.expect,tostring(plain(c.text))) end end)
t.test('auth sequence',function()
  local state=canon.object()
  for i,c in ipairs(CASES.auth) do
    local a={};for j=1,6 do a[j]=plain(c.args[j]) end
    local got
    if c.op=='decide' or c.op=='decide_near' then local x,n,h=S.auth_decide(state,a[1],a[2],a[3],a[4],a[5],a[6]);got=canon.array({x,n,h})
    elseif c.op=='rejected' then got=S.rejected(state,a[1],a[2])
    elseif c.op=='retry_until' then got=S.account_retry_until(state,a[1])  -- a12-70 NANO-A
    else got=S.account_until(state,a[1]) end
    same(got,c.expect,'auth['..i..'] '..c.op)
  end
end)
t.test('accounts',function()
  for _,c in ipairs(CASES.account_sessions) do
    local tunnels={};for i,x in ipairs(c.tunnels) do tunnels[i]=sample(x) end
    same(S.account_sessions(c.uci,tunnels),c.expect)
  end
  for _,c in ipairs(CASES.budget) do
    local rows={};for i,x in ipairs(CASES.account_sessions[1].expect) do rows[i]=sample(x) end
    rows=S.with_budget(rows,plain(c.other),plain(c.limit))
    same(rows,c.expect,'budget')
    for i,r in ipairs(rows) do t.eq(S.budget_full(r),c.full[i]);t.eq(S.budget_full(r,2),c.full2[i]);t.eq(S.budget_near(r),c.near[i]) end
  end
  for _,c in ipairs(CASES.account_text) do t.eq(S.account_text(c.limit,c.accounts,plain(c.lang)),c.expect) end
end)
t.test('probe script and verdicts',function()
  t.eq(S.PROBE_WAIT,12);t.eq(S.PROBE_SECONDS,30)
  t.eq(string.find(S.PROBE_SCRIPT,'udp length 72 counter',1,true)~=nil,true)
  t.eq(string.find(S.PROBE_SCRIPT,'date +%s',1,true),nil)
  local step=S.probe_step({protocol='wireguard',interface='wgclient2'},{group_id='10004',profile_id='2067'})
  t.eq(step[7],'12')
  local io={exec=function() return 12,'hvp w=12 cookie=0 reply=0 all=0 s=12\n' end}
  local v,d=S.probe_full(io,{protocol='wireguard',interface='wgclient2'},{group_id='10004',profile_id='2067'})
  t.eq(v,'silent');t.eq(d,'cookie 0, reply 0, all 0 in 12 s')
  io.exec=function() return 14,'' end
  t.eq(S.probe_full(io,{protocol='wireguard',interface='wgclient2'},{group_id='10004',profile_id='2067'}),nil,'a host name: no verdict')
  t.eq(S.probe_code('loaded','wireguard'),S.LOADED);t.eq(S.PROBE_REJECT['no-answer'],nil)
end)
t.test('a12-71: PROBE_NO_EVIDENCE, account_clear, fresh_ok',function()
  for _,v in ipairs({'silent','loaded','auth-failed','tls-error','no-answer'}) do t.eq(S.PROBE_NO_EVIDENCE[v],true,v) end
  for _,v in ipairs({'ok','neighbour','wait'}) do t.eq(S.PROBE_NO_EVIDENCE[v],nil,v) end
  local files={['/run/'..S.STATE]='{"account":{"since":1,"until":99999999999,"hosts":["a","b"],"last":2,"events":2},"auth_recent":[{"t":1,"host":"a"}],"auth":{"1:9_9":{"n":1,"t":1}}}'}
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end}
  t.eq(S.account_clear(io_),true)
  local st=canon.decode(files['/run/'..S.STATE])
  t.eq(st.account,nil);t.eq(st.auth_recent,nil);t.truthy(st.auth~=nil)
  t.eq(S.account_clear(io_),false,'nothing left to drop')
  t.eq(S.account_blocked(io_,1000),nil)
  local H=require('server_health')
  local hio={runtime='/run',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end}
  t.eq(H.fresh_ok(hio,5841,'10004_2000',1000),false)
  H.record_ok(hio,5841,'wireguard','10004_2000',900)
  t.eq(H.fresh_ok(hio,5841,'10004_2000',1000),true);t.eq(H.fresh_ok(hio,5841,'10004_2000',900+H.PROBE_FRESH+1),false)
  t.eq(H.fresh_ok(hio,5841,'10004_2000',800),false,'a clock behind the stamp');t.eq(H.fresh_ok(hio,5841,'10004_2001',1000),false)
  H.record_fail(hio,5841,'wireguard','10004_2000',H.SILENT,950)
  t.eq(H.fresh_ok(hio,5841,'10004_2000',1000),false,'a failure after the success')
end)
t.test('wan_ok (Nano ac50b097 X1)',function()
  t.eq(S.wan_ok({wan=function() return 'eth0' end}),true);t.eq(S.wan_ok({}),true)
  t.eq(S.wan_ok({wan=function() return nil end}),false);t.eq(S.wan_ok({wan=function() error('x') end}),true)
end)
t.test('txrx_state memory and wait',function()
  local clock,stats,files=1000,{rx='500',tx='100'},{}
  local io={runtime='/run',read=function(p)
      local k=string.match(p,'^/sys/class/net/ovpnclient2/statistics/(%a+)_bytes$');if k then return stats[k] end;return files[p] end,
    write=function(p,x) files[p]=x;return true end,clock=function() return clock end,sleep=function(s) clock=clock+s;stats.tx='5000' end}
  t.eq(S.txrx_state(io,'ovpnclient2'),'unknown')
  clock=clock+20;stats.tx='9000'
  t.eq(S.txrx_state(io,'ovpnclient2'),'broken')
  files={};stats.tx='100'
  t.eq(S.txrx_state(io,'ovpnclient2',true),'broken')
end)

t.run()
