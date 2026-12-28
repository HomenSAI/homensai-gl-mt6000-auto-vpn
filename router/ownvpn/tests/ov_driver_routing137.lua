-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-137 stage 1 (routing and kill-switch safety, independent audit 12.12: C1 C2 C3 C6 C7 C13): the Lua side of
-- test_ov_routing137.py. One JSON case on stdin -> one JSON result on stdout (the same shapes as the py_* helpers there).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_routing137.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function copy(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=copy(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local C=require('ov_codes').code
local K=require('ov_kernel')
local P=require('ov_plan')
local E=require('ov_exec')

local function steps_of(plan)  -- the shape py_steps gives: [phase, argv text, has undo, ok_rc text]
  local out={}
  for i,s in ipairs(plan.steps) do
    local rc={}
    for j,x in ipairs(s.ok_rc or {}) do rc[j]=tostring(x) end
    out[i]={s.phase,s.kind=='cmd' and table.concat(s.argv,' ') or ('wait '..tostring(s.wait)),s.undo~=nil,table.concat(rc,',')}
  end
  return out
end

local out
if case.op=='missing' then
  out={}
  for i,c in ipairs(case.pairs) do out[i]=table.concat(P.routing_missing(c[1],c[2],c[3]),' ') end
elseif case.op=='build' then
  out={}
  for i,c in ipairs(case.plans) do out[i]=steps_of(P.build(c[1],c[2],c[3]==true)) end
elseif case.op=='split' then
  out={}
  for i,t in ipairs(case.texts) do
    local ours,foreign=K.split_rules(t,case.marks)
    out[i]={ours=ours or false,foreign=foreign or false}
  end
elseif case.op=='guard' then
  out={}
  for i,t in ipairs(case.texts) do
    local g=K.nft_guard(t)
    if g==nil then out[i]='nil' else out[i]=tostring(g) end
  end
elseif case.op=='observe' then
  out={}
  for i,raw in ipairs(case.raws) do
    local r=K.observe(raw,case.model,{},case.hint or {})
    out[i]={code=r.code,rules=r.observed and r.observed.rules or false,foreign_rules=r.foreign_rules or false,
      nft_present=r.observed and r.observed.nft_present or false,nft_broken=r.observed and r.observed.nft_broken or false}
  end
elseif case.op=='killswitch' then  -- routing_killswitch with the `ip -j -4 rule show` answer of the case
  out={}
  for i,c in ipairs(case.reads) do
    local calls={}
    local ctx={run=function(_,argv)
      if argv[1]=='ip' and argv[2]=='-j' then return c[1],c[2] or '','' end
      calls[#calls+1]=table.concat(argv,' ')
      return 0,'',''
    end}
    local ok=E.routing_killswitch(ctx,case.model)
    out[i]={ok=ok,calls=calls}
  end
elseif case.op=='tick' then  -- App:tick_guard + rule_foreign_note through cmd_tick (see py_tick)
  local A=dofile(dir..'/ov_main.lua')
  local ev={}
  local app=A.new(case.conf,case.ram,function(l) ev[#ev+1]='say:'..(string.match(tostring(l),'(VPN%-OWN%-%d+)') or '') end)
  app.root=''
  app.ctx.run=function(_,argv)  -- a13-137 R2-1: the guard's own `ip route del` is an event (see py_tick)
    if type(argv)=='table' and argv[1]=='ip' and argv[2]=='route' and argv[3]=='del' then ev[#ev+1]='run:'..table.concat(argv,' ') end
    return 0,'',''
  end
  app.killswitch_rearm=function(_,rb) ev[#ev+1]=rb==true and 'rearm!' or 'rearm' end  -- R11: '!' = rebuilt
  app.ctx.sleep=function() end
  app.mode=function() return 'on' end
  app.mode_allowed=function() return {ok=true,bad=false} end
  app.model=function() return copy(case.model) end
  app.own_sync=function() return true end
  app.own_purge=function(_,m) return m end
  app.fw_backend=function() return 'nft' end
  app.committed=function() return copy(case.committed) end
  app.want=function() return copy(case.committed or {}) end
  app.settings_changed=function() return false end
  app.killswitch_routes=function() ev[#ev+1]='killswitch' end
  app.converge=function(_,_,_,kind) ev[#ev+1]='converge:'..tostring(kind);return {phase='COMMITTED'} end
  app.lanes_sync=function() error('STEER') end
  app.ovcheck=copy(case.ovcheck or {})
  out={}
  for _,t in ipairs(case.ticks) do
    local n=#t.kernel
    local i=0
    app.kernel=function()
      ev[#ev+1]='kernel'
      i=i+1
      local r=copy(t.kernel[math.min(i,n)])
      local ob=r.observed;if ob==json.null then ob=nil end  -- R3-1: a failed read
      return {code=C('OWN-PLAN-NOOP'),observed=ob,foreign_rules=r.foreign_rules,foreign_routes=r.foreign_routes,handshakes={}}
    end
    app.tick_gate=function() return nil end
    app.frozen=false
    ev={}
    local ok,ret=pcall(app.cmd_tick,app)
    if not ok then
      if string.find(tostring(ret),'STEER',1,true) then ret='steer' else error(ret) end
    end
    out[#out+1]={ret=ret,ev=ev}
  end
elseif case.op=='status_guard' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function() end)
  out={}
  for i,k in ipairs(case.reads) do out[i]=app:status_guard_of(k,'nft') end
end
print(json.encode(out))
