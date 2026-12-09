-- flow_reset.lua + its two call sites (transaction COMMITTED, rollback ROLLED-BACK). The decision cases are shared
-- with tests/test_flow_reset.py (tests/flow_reset_cases.json): Lua and Python drop exactly the same flows.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local F=require('flow_reset')
local T=require('transaction')
local R=require('rollback')

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local DATA=canon.decode(read_file(t.here..'/../flow_reset_cases.json'))
local CASES=DATA.cases
local function plain(v) if v==canon.null then return nil end;return v end

for _,case in ipairs(CASES) do
  t.test('shared: '..case.name,function()
    local ran,logs,scripts={},{},{}
    local ctx={config=plain(case.config),old_status=plain(case.old),new_status=plain(case.new),
      exec=function(argv)
        ran[#ran+1]=argv
        if case.exec.raise==true then error('runner failed') end
        return canon.number(case.exec.rc),case.exec.out,case.exec.timed_out==true
      end,
      log=function(line) logs[#logs+1]=line end}
    if case.nft~=nil then
      ctx.rst=function(script)
        scripts[#scripts+1]=script
        if case.nft.raise==true then error('nft runner failed') end
        return canon.number(case.nft.rc),false
      end
    end
    local result=F.run(ctx)
    local e=case.expect
    t.eq(result.code,e.code,'code');t.eq(result.deleted,canon.number(e.deleted),'deleted');t.eq(result.address,plain(e.address),'address')
    if plain(e.argv)==nil then t.eq(#ran,0,'no command') else t.eq(#ran,1,'one command');t.eq(canon.array(ran[1]),e.argv,'argv') end
    if e.logs~=nil then t.eq(canon.array(logs),e.logs,'logs')
    elseif plain(e.log)==nil then t.eq(#logs,0,'no log') else t.eq(#logs,1,'one log');t.eq(logs[1],e.log,'log') end
    if e.rst~=nil then
      t.eq(result.rst,plain(e.rst),'rst');t.eq(canon.array(scripts),e.scripts,'scripts')
      if plain(e.rst)~=nil then t.eq(result.tcp,canon.number(e.tcp),'tcp');t.eq(result.armed,canon.number(e.armed),'armed') end
    else t.eq(result.rst,nil,'without the opt-in nothing new is attempted') end
  end)
end

for _,case in ipairs(DATA.remove) do
  t.test('shared: '..case.name,function()
    local steps,ran,logs={},{},{}
    for i,s in ipairs(case.steps) do steps[i]=s end
    local result=F.remove({exec=function(argv)
        ran[#ran+1]=argv
        local step=table.remove(steps,1)
        if step.raise==true then error('runner failed') end
        return canon.number(step.rc),step.out,step.timed_out==true
      end,log=function(line) logs[#logs+1]=line end})
    t.eq(result,case.expect.result,'result');t.eq(canon.array(ran),case.expect.argvs,'argvs');t.eq(canon.array(logs),case.expect.logs,'logs')
    t.eq(#steps,0,'every step was used')
  end)
end

t.test('remove survives a failing log',function()
  t.eq(F.remove({exec=function() return 124,'',true end,log=function() error('log failed') end}),'failed')
end)

for _,row in ipairs(DATA.rst_enabled) do
  t.test('shared rst_enabled: '..tostring(plain(row.config)),function() t.eq(F.rst_enabled(plain(row.config)),row.expect) end)
end

t.test('the reset batch is bounded by RST_MAX and the log says how many were armed',function()
  t.eq(F.RST_MAX,canon.number(DATA.rst_max))
  local parts={}
  for i=0,F.RST_MAX+49 do parts[#parts+1]=string.format('tcp 6 1 ESTABLISHED src=192.168.12.2 dst=1.1.1.1 sport=%d dport=443\n',1000+i) end
  local out=table.concat(parts)
  t.eq(#F.flows(out),F.RST_MAX+50)
  local script=F.rst_script(F.flows(out))
  local _,n=string.gsub(script,' %. 443',''); t.eq(n,F.RST_MAX)
  local logs={}
  local result=F.run({config="option flow_reset_rst '1'\n",old_status=plain(CASES[4].old),new_status=plain(CASES[4].new),
    exec=function() return 0,out,false end,rst=function() return 0,false end,log=function(l) logs[#logs+1]=l end})
  t.eq(result.tcp,F.RST_MAX+50);t.eq(result.armed,F.RST_MAX)
  t.eq(logs[#logs],string.format('FLOW-RESET-RST-DONE: tcp %d armed %d ttl 60',F.RST_MAX+50,F.RST_MAX))
end)

t.test('the command never names a mark, a protocol or a WAN device: only the old NAT address',function()
  t.eq(canon.array(F.argv('10.5.0.2')),canon.array({'conntrack','-D','-f','ipv4','--reply-dst','10.5.0.2','--src-nat'}))
  t.eq(F.TIMEOUT,1)
end)

local function recorder(env)
  local calls={}
  env.backend.flow_reset=function(old,new) calls[#calls+1]={old,new};return {code='FLOW-RESET-DONE',deleted=1} end
  return calls
end

t.test('reset_old_flows: roles, missing backend method, failures are a code only',function()
  local env=t.env()
  local value={source='wireguard:peer_1',target='openvpn:1_1'}
  t.eq(T.reset_old_flows(env,value,'target'),nil,'fake backend without flow_reset: nothing')
  local calls=recorder(env)
  t.eq(T.reset_old_flows(env,value,'target'),'FLOW-RESET-DONE')
  t.eq(T.reset_old_flows(env,value,'source'),'FLOW-RESET-DONE')
  t.eq(calls,{{'wireguard:peer_1','openvpn:1_1'},{'openvpn:1_1','wireguard:peer_1'}})
  t.eq(T.reset_old_flows(env,value,nil),nil,'unknown role: no guess');t.eq(#calls,2)
  env.backend.flow_reset=function() error('boom') end
  t.eq(T.reset_old_flows(env,value,'target'),'FLOW-RESET-FAILED')
  env.backend.flow_reset=function() error(setmetatable({code='COMMAND-FAILED'},require('auto_control').Refused),0) end
  t.eq(T.reset_old_flows(env,value,'target'),'FLOW-RESET-FAILED')
end)

-- a12-19 B (plug 12.11.2026 alpha12-18 P2: 7.5 s LAN gap while the own carry carried the LAN through the boot rollback whose end ran
-- FLOW-RESET-DONE): the flows of an own carry on the channel just left are kept. Python twin: test_flow_reset.py test_a1219_*
t.test('a1219 B: the flows of an own carry on the channel left are kept',function()
  local env=t.env()
  local value={source='wireguard:peer_1',target='openvpn:1_1'}
  local calls=recorder(env)
  local pair=require('pair')
  local orig_marker=pair.carry_marker
  local durable=package.loaded['durable'];local logs={}
  package.loaded['durable']={log=function(text) logs[#logs+1]=text end,boot_step=function() end}
  local marker={own=true,carrier='openvpn:1_1',dev='ovpnclient1'}
  pair.carry_marker=function() return marker end
  local ok,err=pcall(function()
    t.eq(T.reset_old_flows(env,value,'source'),'FLOW-RESET-CARRIED');t.eq(#calls,0)
    t.eq(logs[1],'FLOW-RESET-CARRIED: the own carry on openvpn:1_1 routes the LAN; no flow reset for openvpn:1_1')
    -- a12-20: ANY active own carry skips it (rule 5000 routes every LAN flow by the carrier); the reset follows a real egress change
    -- (pair_own flow_move, FLOW-RESET-MOVED). Python twin: test_flow_reset.py test_a1219_*
    t.eq(T.reset_old_flows(env,value,'target'),'FLOW-RESET-CARRIED','a12-20: the carry on the new channel too');t.eq(#calls,0)
    t.eq(logs[2],'FLOW-RESET-CARRIED: the own carry on openvpn:1_1 routes the LAN; no flow reset for wireguard:peer_1')
    marker.own=false;t.eq(T.reset_old_flows(env,value,'source'),'FLOW-RESET-DONE','released carry')
    -- a12-19 review: the real journal roles are profiles {id,name,...}
    marker.own=true
    local prof={source={id='wireguard:peer_1',name='wireguard:peer_1'},target={id='openvpn:1_1',name='openvpn:1_1'}}
    local n=#calls
    t.eq(T.reset_old_flows(env,prof,'source'),'FLOW-RESET-CARRIED','profile roles: the carry is kept');t.eq(#calls,n)
    marker=nil;t.eq(T.reset_old_flows(env,value,'source'),'FLOW-RESET-DONE','no carry')
    pair.carry_marker=function() error('ram') end
    t.eq(T.reset_old_flows(env,value,'source'),'FLOW-RESET-DONE','any doubt: as before')
    t.eq(#calls,3)
  end)
  pair.carry_marker=orig_marker;package.loaded['durable']=durable
  if not ok then error(err,0) end
end)

local function pair_attempt(env)
  local opts={control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})}
  return T.attempt(env,env.backend.selection,env.run.wall()+3600,false,opts)
end

t.test('failover COMMITTED resets the flows of the primary just left, once, after the guard',function()
  local env=t.env()
  local calls=recorder(env)
  local order={}
  local guard=env.backend.guard
  env.backend.guard=function(...) order[#order+1]='guard';return guard(...) end
  local reset=env.backend.flow_reset
  env.backend.flow_reset=function(...) order[#order+1]='reset';return reset(...) end
  pair_attempt(env)
  t.eq(t.journal(env).phase,'COMMITTED')
  t.eq(calls,{{'wireguard:peer_1','openvpn:1_1'}})
  t.eq(order[#order],'reset','the reset is the last router step');t.truthy(order[1]=='guard','guard before the reset')
end)

t.test('a failed reset never fails or undoes the committed switch',function()
  local env=t.env()
  env.backend.flow_reset=function() error('conntrack exploded') end
  pair_attempt(env)
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED');t.eq(env.backend.kernel,{'r2','r1'})
end)

t.test('return to the primary (finish_committed -> ROLLED-BACK) resets the reserve flows',function()
  local env=t.env()
  pair_attempt(env)
  local calls=recorder(env)
  local j=t.journal(env)
  T.finish_committed(env,j,'PRIMARY-STABLY-RECOVERED')
  j=t.journal(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(env.backend.kernel,{'r1','r2'})
  t.eq(calls,{{'openvpn:1_1','wireguard:peer_1'}})
end)

t.test('a failed switch rolled back after the kernel write resets the reserve flows; a refusal before any write does not',function()
  local env=t.env()
  local calls=recorder(env)
  env.backend.fail_apply='VENDOR-APPLY-FAILED'
  t.code('VENDOR-APPLY-FAILED',pair_attempt,env)
  t.eq(t.journal(env).phase,'ROLLED-BACK')
  t.eq(calls,{{'openvpn:1_1','wireguard:peer_1'}})
  local env2=t.env()
  local calls2=recorder(env2)
  env2.backend.blockers={'VENDOR-SETTLING'}
  pcall(pair_attempt,env2)
  t.eq(#calls2,0,'nothing moved, nothing reset')
end)

t.test('rollback.lua and transaction.lua call the same helper',function()
  local text=read_file(t.here..'/../../files/usr/lib/homensai-vpn/lua/rollback.lua')
  t.truthy(string.find(text,'T.reset_old_flows(env,value,',1,true))
  t.eq(type(R.rollback),'function')
end)

t.run()
