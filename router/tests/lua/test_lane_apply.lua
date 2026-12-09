-- lane_apply.lua (lanes step 3b, the apply engine). Shared cases with tests/test_lane_apply.py (tests/lane_apply_cases.json).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local A=require('lane_apply')
local NULL=canon.null
local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../lane_apply_cases.json'))
local function same(actual,expect,name)
  local a,e=canon.encode(actual==nil and NULL or actual),canon.encode(expect)
  if a~=e then error((name or '?')..'\n  got    '..a..'\n  expect '..e,0) end
end

t.test('order, plan, filter guard',function()
  for _,c in ipairs(CASES.order) do same(A.rule_order(c.text),c.expect,'order') end
  for _,c in ipairs(CASES.plan) do same(A.jump_plan(c.text,c.first,c.second),c.expect,c.first..'/'..c.second) end
  for _,c in ipairs(CASES.guard) do t.eq(A.filter_guard(c.before,c.after,c.moved),c.expect,c.name) end
end)
t.test('run and resume',function()
  for _,c in ipairs(CASES.run) do
    local log,files,queue=canon.array({}),{},{}
    for i,x in ipairs(c.rcs==nil and {} or (c.rcs==NULL and {} or c.rcs)) do queue[i]=x end
    local io_={runtime='/run',exec=function(a) log[#log+1]=a;local rc=table.remove(queue,1);return rc or 0,'' end,
      read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end}
    local got
    if c.resume==true then got=A.resume(io_,c.record)
    elseif c.async==true then got=A.apply_async(io_,c.record,c.now,true)  -- a12-65: the repair move's phase 1
    else got=A.run(io_,c.record,function() if type(c.verified)=='string' then return c.verified end;return c.verified==true end) end
    same(got,c.expect,c.name);same(log,c.expect_exec,c.name..' (exec)')
    if c.pending~=nil and c.pending~=NULL then t.eq(A.pending(c.record),c.pending,c.name) end
  end
end)

t.test('part 2: hand-off, plan, delta, rebind, journal context',function()
  for _,c in ipairs(CASES.request) do
    if c.decision~=nil then same(A.request(c.decision,c.now),c.expect,c.name)
    else t.eq(A.request_valid(c.row,c.now,c.settings),c.valid,c.name) end
  end
  for _,c in ipairs(CASES.plan_for) do same(A.plan_for(c.text,c.row,c.lists,c.pair~=NULL and c.pair or nil),c.expect,c.name) end
  for _,c in ipairs(CASES.verify) do  -- a12-65: the verdict of a repair move verified without the lock
    local verdict=A.verify_verdict(c.record,c.rows,c.handshake==true,c.now)
    t.eq(verdict,c.expect,c.name);same(A.verify_finish(c.record,verdict,c.now),c.finish,c.name..' (finish)')
  end
  for _,c in ipairs(CASES.delta) do
    local d=A.delta(c.before,c.after,c.lane,c.kind)
    same(d,c.expect,c.name)
    if d~=nil then
      local ids=canon.array({});for i,x in ipairs(c.before) do ids[i]=x[2] end
      same(A.transform(ids,d),c.transform,c.name..' (transform)')
    end
  end
  for _,c in ipairs(CASES.rebind) do
    local ok,value,journal=pcall(A.rebind,c.state,c.journal,c.live_order,c.live_hash,c.delta)
    local got
    if ok then got=canon.object({state=value,journal=journal==nil and NULL or journal,error=NULL})
    else got=canon.object({state=NULL,journal=NULL,error=value}) end
    same(got,c.expect,c.name)
  end
  for _,c in ipairs(CASES.journal_context) do
    local rec=c.record;if rec==NULL then rec=nil end
    same(A.journal_context(rec,c.lane_id,c.now),c.expect,c.name)
    same(A.times_after(rec,c.now),c.times_after,c.name..' (times)')
  end
  for _,c in ipairs(CASES.fold) do
    local rec=c.record;if rec==NULL then rec=nil end
    same(A.fold(rec),c.expect,c.name..' (fold)')
    for _,l in ipairs({6010,6020,6030,6040}) do same(A.lane_memory(rec,l),c.memory[tostring(l)],c.name..' (memory '..l..')') end
    for _,l in ipairs({6010,6020}) do same(A.journal_context(rec,l,4500),c.context[tostring(l)],c.name..' (context '..l..')') end
  end
  for _,c in ipairs(CASES.backoff) do
    local prev=c.previous;if prev==NULL then prev=nil end
    same(A.backoff(prev,c.lane_id,c.note,c.now),c.expect,c.name)
  end
end)

t.run()
