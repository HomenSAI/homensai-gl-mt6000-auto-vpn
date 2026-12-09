-- a12-18 part A: the monitor side of lane_audit (Lua twin of tests/test_lane_audit_monitor.py, shared cases).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local A=require('lane_audit')
local NULL=canon.null
local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../lane_audit_monitor_cases.json'))
local function same(a,e,name) local x,y=canon.encode(a==nil and NULL or a),canon.encode(e);if x~=y then error(name..'\n  got    '..x..'\n  expect '..y,0) end end

t.test('news: log once, gone and back again',function()
  for i,c in ipairs(CASES.news) do
    local seen=c.seen;if seen==NULL then seen=nil end
    local new,keys=A.news(CASES.findings,seen)
    same(new,c.new,'new '..i);same(keys,c.keys,'keys '..i)
  end
end)
t.test('key, log line, page rows, Telegram texts',function()
  for i,r in ipairs(CASES.rows) do
    t.eq(A.key(r.finding),r.key,'key '..i);t.eq(A.log_line(r.finding),r.log,'log '..i)
    same(A.events(canon.array({r.finding}),canon.float(1762700000.5)),r.events,'events '..i)
    t.eq(A.telegram_text(r.finding,'ru'),r.ru,'ru '..i);t.eq(A.telegram_text(r.finding,'en'),r.en,'en '..i);t.eq(A.telegram_text(r.finding,nil),r.both,'both '..i)
  end
end)
t.test('places_of and invite',function()
  for _,v in ipairs(CASES.views) do
    local view=v.view;if view==NULL then view=nil end
    same(canon.object(A.places_of(view)),v.places,'places '..v.name);same(A.invite(view),v.invite,'invite '..v.name)
  end
end)
t.test('Telegram: one message per new finding, forgotten when resolved (telegram.lane_audit_notice)',function()
  package.path=t.here..'/stubs/?.lua;'..package.path
  local telegram=require('telegram')
  local env={files={},sent={},failures={}}
  local d={runtime='/run/homensai-vpn',persist='/persist'}
  function d.read(p) return env.files[p] end
  function d.write(p,x) env.files[p]=x end
  function d.remove(p) env.files[p]=nil end
  function d.is_link() return false end
  function d.lock(fn) return true,fn() end
  function d.language() return 'en' end
  function d.send(config,text) local f=table.remove(env.failures,1);if f then error(f,0) end;env.sent[#env.sent+1]=text end
  local seen,fs={},canon.array({})
  for _,f in ipairs(CASES.findings) do local k=A.key(f);if not seen[k] and #fs<3 then seen[k]=true;fs[#fs+1]=f end end
  local function round(audit,state) d.status=canon.object({lanes=canon.object({audit=audit})});return telegram.lane_audit_notice(d,canon.object(),state,100) end
  local s=round(fs,canon.object())
  t.eq(#env.sent,1);t.truthy(string.find(env.sent[1],'HomenSAI Auto VPN: lane ',1,true)==1,'english text')
  s=round(fs,s);s=round(fs,s);s=round(fs,s);t.eq(#env.sent,3,'one per round, then nothing')
  local rest=canon.array({fs[2],fs[3]})
  s=round(rest,s);for _,k in ipairs(s.lane_audit_told) do t.truthy(k~=A.key(fs[1]),'resolved: forgotten') end
  pcall(telegram.save_state,d,s)
  s=round(fs,s);t.eq(#env.sent,4,'back again: told again')
  t.truthy(telegram.valid(s),'ledger valid')
  pcall(telegram.save_state,d,s);round(fs,canon.object());t.eq(#env.sent,4,'stale runner: the ledger knows')
  d.status=canon.object({lanes=5});t.eq(telegram.lane_audit_notice(d,canon.object(),s,100),s,'junk: unchanged')
end)
t.run()
