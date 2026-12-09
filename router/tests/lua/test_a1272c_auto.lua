-- a12-72c (stand 23.11.2026 test of -72, Auto only; private/fix-a1270/test72-auto/REPORT.ru.md). Python twin: tests/test_a1272c_auto.py (shared cases: tests/a1272c_cases.json).
--   E3  the give-up with no healthy channel starts the pair clients netifd reports stopped (rollback.live_rescue -> revive_pair_clients)
--   E9  the Lua supervisor crashed three times with 'code OVERSIZE-FILE': platform.acceleration_key read /etc/config/mtkhnat with a 4096 byte
--       bound that raised (the Python twin cuts at 4096 bytes); the refusal now names the file
--   E11 SERVER-PICKED, WG-SERVER-NO-HANDSHAKE, PAIR-SERVER-FIRST and LANE-SERVER-REPAIR syslog lines carry their numeric code
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local R=require('rollback')
local S=require('server_pick')
local CM=require('channel_model')
local A=require('lane_apply')
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../a1272c_cases.json'))
local function arr(...) return canon.array({...}) end

t.test('E11: the numeric codes of the server-change and lane-repair syslog lines (shared cases)',function()
  local tunnel={tunnel_id=4192,protocol='openvpn'}
  for code,prefix in pairs(CASES.server_pick_prefix) do
    local line=S.log_line(S[code],tunnel,nil,nil)
    t.eq(string.sub(line,1,#prefix),prefix,code)
  end
  t.eq(CM.SERVER_FIRST_LOG,CASES.server_first_log)
  t.eq(CM.SERVER_FIRST_CODE,'PAIR-SERVER-FIRST')
  t.eq(A.LOG_NUMERIC[A.REPAIR_OK],CASES.lane_repair_numeric)
end)

t.test('E11: no PAIR-SERVER-FIRST log line of pair.lua is untagged',function()
  local text=read_file(t.here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua')
  for line in string.gmatch(text,'[^\n]+') do
    if string.find(line,'log%(') then
      t.eq(string.find(line,'CM.SERVER_FIRST_CODE',1,true),nil,line)
      t.eq(string.find(line,"'PAIR-SERVER-FIRST:",1,true),nil,line)
    end
  end
end)

t.test('E9: the config read for the acceleration cache key is cut at 4096 bytes, never an error',function()
  local platform=require('platform')
  local sys=require('sys')
  local path=os.tmpname()
  local f=assert(io.open(path,'wb'));f:write(string.rep('x',5000));f:close()
  -- the real helpers: sys.read refuses with the file named, sys.read_head cuts
  local ok,err=pcall(sys.read,path,4096)
  t.eq(ok,false);t.eq(type(err)=='table' and err.code,'OVERSIZE-FILE');t.eq(err.path,path)
  t.eq(#sys.read_head(path,4096),4096);t.eq(sys.read_head(path..'.missing',4096),nil)
  os.remove(path)
  -- platform.acceleration_key with an oversized config: the cut text (read_head) or no text (a sys without it), never a raise
  local big=string.rep('c',6000)
  local fake={exists=function() return false end,
              read=function(p,max) if p==platform.ACCELERATION_CONFIG then if max and #big>max then error({code='OVERSIZE-FILE'},0) end return big end return nil end,
              read_head=function(p,n) if p==platform.ACCELERATION_CONFIG then return string.sub(big,1,n) end return nil end}
  local key=platform.acceleration_key(fake)
  t.eq(key,'|0|'..string.rep('c',4096))
  fake.read_head=nil
  local ok2,key2=pcall(platform.acceleration_key,fake)
  t.eq(ok2,true);t.eq(key2,'|0|')
end)

-- the journal of a forward move whose rtp2 dispatch never moved the kernel (the dead primary), as in test_a1265_b.lua
local function interrupted_forward(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=arr('r1','r2'),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  local j=t.journal(env)
  j.phase='APPLYING';j.confirmed=nil;j.failure_code='COMMAND-FAILED';j.rollback_failures=2;j.rtp_dispatched=true
  T.journal_write(env,j)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r1','r2'}
  return t.journal(env)
end

t.test('E3: no healthy channel starts the stopped pair clients (target, then source); a proven carrier starts nothing',function()
  local env=t.env()
  local j=interrupted_forward(env)
  local started={}
  env.backend.inventory=function() return {profiles={{id=j.target,interface='ovpnclient3'},{id=j.source,interface='wgclient2'}}} end
  env.backend.tunnel_start=function(p) started[#started+1]=p.interface;return true end
  env.backend.health_of[j.source]=true
  t.eq(R.live_rescue(env,j),false,'the primary carries and passes');t.eq(#started,0)
  env.backend.health_of[j.source]=false;env.backend.health_of[j.target]=false
  t.eq(R.live_rescue(env,j),false,'no healthy channel');t.eq(started,{'ovpnclient3','wgclient2'})
  t.eq(t.journal(env).phase,'APPLYING','nothing else is touched')
end)

t.test('E3: a raising or refusing starter, a backend without one, never break the give-up',function()
  local env=t.env()
  local j=interrupted_forward(env)
  env.backend.health_of[j.source]=false;env.backend.health_of[j.target]=false
  env.backend.inventory=function() return {profiles={{id=j.target,interface='ovpnclient3'}}} end
  env.backend.tunnel_start=function() error('ubus',0) end
  t.eq(R.live_rescue(env,j),false)
  env.backend.tunnel_start=function() return false end
  t.eq(R.live_rescue(env,j),false)
  env.backend.tunnel_start=nil
  t.eq(#R.revive_pair_clients(env,j),0)
  env.backend.inventory=function() error('inventory',0) end
  env.backend.tunnel_start=function() return true end
  t.eq(#R.revive_pair_clients(env,j),0)
end)

t.test('E3: the revived reserve is proven by the next check and carries the LAN',function()
  local env=t.env()
  local j=interrupted_forward(env)
  env.backend.health_of[j.source]=false;env.backend.health_of[j.target]=false
  env.backend.inventory=function() return {profiles={{id=j.target,interface='ovpnclient3'}}} end
  env.backend.tunnel_start=function(p) env.backend.health_of[j.target]=true;return true end
  t.eq(R.live_rescue(env,j),false,'this check only starts the client')
  t.eq(R.live_rescue(env,t.journal(env)),true,'the next check proves it and moves the LAN')
  t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
end)

t.run()
