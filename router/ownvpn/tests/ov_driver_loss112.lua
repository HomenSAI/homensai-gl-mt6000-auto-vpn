-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-112 loss: the Lua side of test_ov_loss112.py. stdin [{fn, args}] -> [result] (ov_loss / ov_ctl.rank_order / walk_pick / prune /
-- ov_lossd.step / ov_lossd.run with a fake app). usage: lua5.1 ov_driver_loss112.lua <dir of the module's lua files>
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
local L=require('ov_loss')
local LD=require('ov_lossd')
local Ctl=require('ov_ctl')
local E=require('ov_exec')

-- the fake app: RAM dir, settings, a ctx whose run answers from a list of outputs (one per call) and records every argv
local function app_of(a)
  local app={ram=a.ram,settings=a.settings or {},daemon=a.daemon,root=a.root,ov={},said={},events={},argvs={}}
  if a.connecting then app.ov={x={job=true}} end
  local outs=a.outs or {}
  local clock=a.clock or 0
  app.ctx={}
  function app.ctx:run(argv,stdin,max,timeout)
    app.argvs[#app.argvs+1]={argv=argv,timeout=timeout,problem=E.argv_problem(argv)}
    if a.stop_after and #app.argvs==a.stop_after then local f=io.open(app.ram..'/'..L.STOP,'wb');f:write('1\n');f:close() end
    local o=outs[#app.argvs] or ''
    clock=clock+10
    return 0,o,''
  end
  function app.ctx:clock() return clock end
  function app:r(n) return self.ram..'/'..n end
  function app:say(code,fields)
    local f={}
    for i,x in ipairs(fields) do f[i]={x[1],x[2]==nil and json.null or x[2]} end
    self.said[#self.said+1]={code,f}
    return code
  end
  function app:event(line) self.events[#self.events+1]=line end
  function app:model() return a.model end
  function app:self_argv() return {'lua','ov_main.lua','--conf','/c','--ram',self.ram} end
  return app
end

local out={}
for i,c in ipairs(strip(json.decode(io.read('*a')))) do
  local a=c.args or {}
  local r
  if c.fn=='targets' then r=L.targets(a[1],a[2])
 elseif c.fn=='advance' then r=L.advance(a[1],a[2],a[3])
  elseif c.fn=='argv' then r=L.argv(a[1]) or json.null
  elseif c.fn=='batches' then r=L.batches(a[1])
  elseif c.fn=='parse' then r=L.parse(a[1],a[2])
  elseif c.fn=='rank_facts' then r=L.rank_facts(a[1],L.table(a[2]),a[3])
  elseif c.fn=='busy' then r=L.busy(a[1],a[2])
  elseif c.fn=='due' then r=L.due(a[1] or {},a[2],a[3],a[4],a[5])
  elseif c.fn=='ended' then r=L.ended(a[1],a[2],a[3],a[4]) or json.null
  elseif c.fn=='every' then r=L.every(a[1])
  elseif c.fn=='stale_s' then r=L.stale_s(a[1])
  elseif c.fn=='pair_s' then r=L.pair_s(a[1],a[2])
  elseif c.fn=='merge' then r=L.merge(a[1],a[2],a[3]).hosts
  elseif c.fn=='rank_facts_bad' then r=L.rank_facts(a[1],L.table(a[2]),a[3],a[4],a[5])
  elseif c.fn=='summary' then local s=L.summary(a[1],a[2],a[3]);r={s.n,s.bad,s.worst or json.null,s.best_ms or json.null}
  elseif c.fn=='view_row' then r=L.view_row(L.table({hosts=a[1]}),a[2],a[3],a[4])
  elseif c.fn=='rank_order' then r=Ctl.rank_order(a[1],a[2],a[3])
  elseif c.fn=='prune_loss' then r=Ctl.prune(a[1],a[2]).loss or json.null
  elseif c.fn=='walk_pick' then
    local sid=Ctl.walk_pick(a[1],Ctl.prune(a[2],a[4]),a[3],a[4],a[5],{},{})
    r=sid or json.null
  elseif c.fn=='lossd_run' then
    local app=app_of(a[1])
    local n=LD.run(app,a[2])
    r={n=n,doc=E.read_json(app:r(L.FILE)),argvs=app.argvs}
  elseif c.fn=='lossd_step' then
    local app=app_of(a[1])
    app.loss_mem=a[2]
    local st=a[3] or {}
    for _,x in ipairs(a[4] or {}) do  -- the ticks: {now, wan, file doc or nil}
      if x[3]~=nil then E.write_json(app:r(L.FILE),x[3],false) end
      LD.step(app,a[1].model,st,x[2],x[1])
    end
    local f=io.open(app:r(L.STOP),'rb')
    if f then f:close() end
    local sp=a[1].root and E.read_json(a[1].root..'/loss-spawned.json') or nil
    r={mem={start=app.loss_mem.start,last=app.loss_mem.last,run=app.loss_mem.run,t0=app.loss_mem.t0,told=app.loss_mem.told},said=app.said,
      stop=f~=nil,spawned=sp or json.null,events=app.events}
  elseif c.fn=='lossd_facts' then
    local app=app_of(a[1])
    E.write_json(app:r(L.FILE),a[2],false)
    r=LD.facts(app,a[1].model,a[3] or {},a[4]).loss or json.null
  end
  out[i]=r
end
print(json.encode(out))
