-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-82: the Lua side of test_ov_trans.py. One JSON case on stdin -> one JSON result on stdout.
--   seq     ov_trans.observe / feed over steps ({o=now, v=view} | {e=code, n=now, t=t, f=fields} | {restart=true}) -> records
--   seqs    -110 mut: {cases=[steps, ...]} -> [the seq result of each] (many sequences in one process)
--   sum     ov_trans.summary_clean / add / rows / flash_due / fields
--   app     App:trans_observe / App:say with a scripted clock -> the VPN-OWN-203 lines, the RAM and flash summaries per step
--   status  App:cmd_status -> the field transitions
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_trans.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local raw=json.decode(io.read('*a'))
local case=strip(raw)
local Tr=require('ov_trans')
local function fields(f)  -- [[k, v|null], ...] keeping the pairs (a null value = a pair without its value)
  local o={}
  for i,p in ipairs(f or {}) do o[i]={p[1],p[2]} end
  return o
end

local function seq(steps)
  local s=Tr.new()
  local recs={}
  for _,st in ipairs(steps) do
    local got={}
    if st.restart then s=Tr.new()
    elseif st.o~=nil then got=Tr.observe(s,st.o,st.v)
    else got=Tr.feed(s,st.n,st.t,st.e,fields(st.f)) end
    for _,r in ipairs(got) do recs[#recs+1]=r end
  end
  local op={}
  for k in pairs(s.open) do op[#op+1]=k end
  table.sort(op)
  return {recs=recs,open=op}
end
if case.op=='seq' then
  print(json.encode(seq(case.steps)))
  return
end
if case.op=='seqs' then  -- -110 mut: many sequences in one process (test_ov_mut110) -> [{recs, open}, ...]
  local out={}
  for i,steps in ipairs(case.cases) do out[i]=seq(steps) end
  print(json.encode(out))
  return
end

if case.op=='sum' then
  local out={}
  for i,x in ipairs(case.clean) do out[i]=Tr.summary_clean(x) end
  local sm=Tr.summary_new()
  for _,r in ipairs(case.add) do Tr.add(sm,r,case.wall) end
  local due={}
  for i,d in ipairs(case.due) do due[i]=Tr.flash_due(d[1],d[2],d[3]) end
  local fl={}
  for i,r in ipairs(case.add) do
    if i>3 then break end
    local f=Tr.fields(r)
    local o={}
    for j,p in ipairs(f) do o[j]={p[1],p[2]==nil and json.null or p[2]} end
    fl[i]=o
  end
  -- E82-08: the 24 h summary of a given summary at a given wall clock
  local day=nil
  if case.day then day={} for i,d in ipairs(case.day) do day[i]=Tr.rows(Tr.summary_clean(d.sm),d.now).day end end
  print(json.encode({clean=out,sum=sm,rows=Tr.rows(sm),due=due,fields=fl,again=Tr.summary_clean(json.decode(json.encode(sm))),day=day}))
  return
end

local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local T=0
local function new()
  local app=A.new(case.conf,case.ram,function() end)
  app.root=case.root
  app.ctx.clock=function() return T end
  app.ctx.wall=function() return case.wall end
  app.settings.clock='trusted'
  app.ctx.run=function(_,args)
    if args[1]=='ubus' then return 0,'{"up": false}','' end
    return 1,'',''
  end
  return app
end

if case.op=='app' then
  local app=new()
  app.trans=Tr.new()
  local snaps={}
  for _,st in ipairs(case.steps) do
    T=st.t
    if st.model then app:trans_observe(st.model,st.probes or {},st.st or {},st.t)
    elseif st.restart then app=new();app.trans=Tr.new()
    else app:say(st.e,fields(st.f)) end
    local sm=E.read_json(app:p('transitions.json'))
    local rm=E.read_json(app:r('transitions.json'))
    snaps[#snaps+1]={flash=sm and Tr.summary_clean(sm).kinds or json.null,ram=rm and Tr.summary_clean(rm).kinds or json.null}
  end
  local lines={}
  local f=io.open(app:r('events.log'),'rb')
  if f then
    for l in f:lines() do
      local rest=string.match(l,'^[0-9.]+ (VPN%-OWN%-203 .*)$')
      if rest then lines[#lines+1]=rest end
    end
    f:close()
  end
  print(json.encode({lines=lines,snaps=snaps}))
  return
end

if case.op=='status' then
  T=5000.25
  local last
  local app=A.new(case.conf,case.ram,function(l) last=l end)
  app.root=case.root
  app.ctx.clock=function() return T end
  if case.wall then app.ctx.wall=function() return case.wall end;app.settings.clock='trusted' end  -- E82-08: the day summary reads the wall clock (see py app())
  app.ctx.run=function(_,args)
    if args[1]=='ubus' then return 0,'{"up": false}','' end
    return 1,'',''
  end
  app:cmd_status()
  local st=json.decode(last)  -- a12-82: + the read-only page fields (servers, holds, settings)
  print(json.encode({transitions=st.transitions,servers=st.servers,holds=st.holds,hosts=st.hosts,settings=st.settings}))
  return
end
