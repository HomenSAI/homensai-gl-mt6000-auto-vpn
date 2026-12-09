-- Trace-conformance driver of the lane apply, Lua line (tools/formal/trace_lanes.py, lanes step 3b part 2). Python twin:
-- tests/trace_driver_lanes.py (the same events, the same abstract state read back): the REAL pair.lane_start /
-- pair.lane_resume_boot on the fake router of tests/lua/lanes_world.lua.
--   lua5.1 router/tests/lua/trace_driver_lanes.lua scenarios.json traces.json
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local A=require('lane_apply')
local P=pair.policy
local NULL=canon.null
local L=dofile(t.here..'/lanes_world.lua')(t)
local PHASES={APPLYING=true,VERIFYING=true,DONE=true,['ROLLING-BACK']=true,['ROLLED-BACK']=true,FAILED=true}
local ON=canon.object({lanes='1',lanes_auto='6010'})

local function read(path) local f=assert(io.open(path,'rb'));local x=f:read('*a');f:close();return x end

local function driver(lanes,start)
  local env,W,state=L.world({lanes=lanes,start=start=='jumped' and 'jumped' or nil,journal='rolled-back'})
  local D={env=env,W=W,p1=true,p2=true,pup=true,wan=true,new_good=true,req='-',kind=nil,crashed=false,lanes=lanes,auto=true,press=false}
  local marker=env.runtime..'/'..pair.OWNER_WAITING
  W.health=function(id)
    if D.press then  -- the owner presses Stop while the lane change is being verified
      env.run.fs.write_atomic(marker,canon.encode(canon.object({token='d',time=canon.float(env.run.wall()),kind='stop'})))
      D.press=false
    end
    if D.kind=='server' then return D.new_good end
    if string.find(id,'^wireguard:') then return D.p1 end
    return D.p2
  end
  function D.lane(i)
    local idx,opt={},{}
    for k,r in ipairs(W.R.committed) do idx[r[1]]=k;opt[r[1]]=r[3] end
    local first=idx['lane'..i..'_ov']<idx['lane'..i..'_wg'] and 2 or 1
    local moved=(opt['lane'..i..'_wg'].peer_id~=tostring(100+i))~=(opt['lane'..i..'_ov'].client_id~=tostring(200+i))
    return canon.array({first,moved and 1 or 0,opt['lane'..i..'_ov'].enabled=='1' and 1 or 0})
  end
  function D.want()
    local first=D.lane(1)[1]
    local carrying=D.p2
    if first==1 then carrying=D.p1 end  -- not 'a and b or c': b may be false
    if not D.wan or not (D.pup or carrying or lanes>1) then return '-' end
    if first==2 and D.p1 then return 'return' end
    if not carrying then return (first==1 and D.p2) and 'protocol' or 'server' end
    return '-'
  end
  function D.hand_off(kind)
    local first=D.lane(1)[1]
    local opt={};for _,r in ipairs(W.R.committed) do opt[r[1]]=r[3] end
    local row
    if kind=='protocol' then row=canon.object({lane_id=6010,action='protocol',tunnel_id=6010,to_tunnel_id=6011,from=NULL,to=NULL})
    elseif kind=='return' then row=canon.object({lane_id=6010,action='return',tunnel_id=6011,to_tunnel_id=6010,from=NULL,to=NULL})
    elseif first==1 then
      local cur=opt.lane1_wg.peer_id
      row=canon.object({lane_id=6010,action='server',tunnel_id=6010,to_tunnel_id=NULL,from='10004_'..cur,to='10004_'..(cur=='101' and '999' or '101')})
    else
      local cur=opt.lane1_ov.client_id
      row=canon.object({lane_id=6010,action='server',tunnel_id=6011,to_tunnel_id=NULL,from='1_'..cur,to='1_'..(cur=='201' and '999' or '201')})
    end
    env.run.advance(1)  -- every hand-off is a new one (it is acted on once, by its time)
    W.hand_off_row(row)
    D.kind=kind
  end
  function D.bound()
    local ok,res=pcall(function()
      local st=pair.read_state(env)
      local lo,lh=env.backend.order()
      return W.identity(W.rows())==st.network_identity and env.net.changed(st,W.configs())==false
        and P.state_order_matches(st,W.journal,lo,lh)==true
        and canon.encode(st.selected_policy.order)==canon.encode(lo) and st.selected_policy.hash==lh
    end)
    return ok and res==true
  end
  function D.observe()
    local rec=W.record()
    local ok,st=pcall(pair.read_state,env)
    local rt=canon.array({});for i=1,lanes do rt[i]=D.lane(i) end
    local up=canon.array({canon.array({D.p1,D.p2})});for i=2,lanes do up[i]=canon.array({true,true}) end
    return canon.object({jr=(rec and PHASES[rec.phase]) and rec.phase or 'NONE',lc=ok and canon.is_object(st) and st.lane_change~=nil or false,
      rt=rt,bound=D.bound(),req=D.req,up=up,pup=D.pup,wan=D.wan,auto=D.auto,owner=pair.owner_waiting(env)~=nil})
  end
  function D.run_pass(die,power,foreign)
    local st=pair.read_state(env)
    if foreign then W.foreign=function(R) for _,r in ipairs(R.committed) do if r[1]=='pair_ov' then r[3].enabled='0' end end end end
    W.R.calls=0;W.R.die=die
    pcall(pair.lane_start,env,st,ON,env.revision,W.journal)
    local died=W.R.dead
    W.R.die=nil;W.R.dead=false;W.foreign=nil
    if died and power then W.R.staged=nil;W.R.net_staged=nil end
    W.files[env.runtime..'/'..A.REQUEST]=nil
    D.req='-'
    return died
  end
  function D.event(e)
    if e=='p1_down' or e=='p1_up' then D.p1=(e=='p1_up')
    elseif e=='p2_down' or e=='p2_up' then D.p2=(e=='p2_up')
    elseif e=='pair_down' or e=='pair_up' then D.pup=(e=='pair_up')
    elseif e=='wan_down' or e=='wan_up' then D.wan=(e=='wan_up')
    elseif e=='new_good' or e=='new_bad' then D.new_good=(e=='new_good')
    elseif e=='dispatch' then
      local want=D.want()
      if want~='-' then D.hand_off(want) elseif D.req~='-' then W.files[env.runtime..'/'..A.REQUEST]=nil end
      D.req=want
    elseif e=='pass' or e=='pass_foreign' then D.run_pass(nil,false,e=='pass_foreign')
    elseif e=='pass_stop' then
      D.press=true;D.run_pass(nil,false,false)
      if D.press then D.press=false;return 'pass' end  -- nothing was verified (no hand-off): a plain pass
    elseif e=='stop_honoured' then
      if pair.owner_waiting(env)==nil then return nil end
      env.run.fs.remove(marker);D.auto=false
    elseif string.find(e,'^crash@') or string.find(e,'^power@') then
      local kind,at=string.match(e,'^(%a+)@(%d+)$')
      D.crashed=D.run_pass(tonumber(at),kind=='power',false)
      if not D.crashed then return 'pass' end
    elseif e=='boot' then
      if not D.crashed then return nil end
      D.crashed=false
      pair.lane_resume_boot(env)
      D.kind=nil
    end
    return e
  end
  return D
end

local scenarios=canon.decode(read(arg[1]))
local out=canon.array({})
for _,sc in ipairs(scenarios) do
  local trace=canon.object({name=sc.name,steps=canon.array({})})
  local ok,err=pcall(function()
    local D=driver(sc.lanes,sc.start)
    trace.steps[#trace.steps+1]=canon.object({event='init',obs=D.observe()})
    for _,e in ipairs(sc.events) do
      local done=D.event(e)
      if done~=nil then
        trace.steps[#trace.steps+1]=canon.object({event=done,obs=D.observe()})
        if done=='pass_foreign' or done=='stop_honoured' then break end
      end
    end
  end)
  if not ok then trace.error=tostring(type(err)=='table' and (err.code or canon.encode(err)) or err) end
  out[#out+1]=trace
end
local f=assert(io.open(arg[2],'wb'));f:write(canon.encode(out));f:close()
