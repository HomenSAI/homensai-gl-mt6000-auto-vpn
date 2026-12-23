-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-112 loss: the DAEMON side of the background loss probe (ov_loss = the pure rules). Python twin: py/ov_lossd.py
-- (the reference: read its header - facts before the controller, step after the tick, stop with the mode, run = the round's own
-- process `loss-probe <token>`, read for the servers page). The App's own state (RAM): app.loss_mem; under --root (tests) the command
-- line of a new round goes to <root>/loss-spawned.json.
--   M.facts(app,model,st,now) M.step(app,model,st,wan,now) M.stop(app) M.run(app,token) M.read(app)
local L=require('ov_loss')
local E=require('ov_exec')
local codes=require('ov_codes')
local M={}
local function C(k) return codes.code(k) end
local function num(v) return type(v)=='number' and v==v end
local function qsh(s) return "'"..(string.gsub(s,"'","'\\''")).."'" end
local function exists(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end

local function mem(app,now)
  local m=app.loss_mem
  if type(m)~='table' then m={start=now,told=false};app.loss_mem=m end
  return m
end
local function setting(app,k)
  local v=type(app.settings)=='table' and app.settings[k] or nil
  if not num(v) then v=L.SETTINGS[k] end
  if k=='loss_every' then v=L.every(v) end  -- a12-113 (review B LOW-3): 0 = off, else >= EVERY_MIN
  return v
end
local function doc_of(app)
  local d=E.read_json(app:r(L.FILE))
  return type(d)=='table' and d or {}
end

function M.read(app)
  local ok,v=pcall(function() return L.table(doc_of(app)) end)
  return ok and v or {}
end

function M.facts(app,model,st,now)
  local ok,err=pcall(function()
    st.loss=nil
    if setting(app,'loss_every')<=0 then return end
    local lo=L.rank_facts(model,M.read(app),now,L.stale_s(setting(app,'loss_every')),setting(app,'loss_bad'))  -- a12-113 (see py)
    if next(lo)~=nil then st.loss=lo end
  end)
  if not ok then app:event('loss-facts '..tostring(err):sub(1,80)) end
  return st
end

local function connecting(app)
  for _,t in pairs(app.ov or {}) do if t.job~=nil then return true end end
  return false
end
local function stop_file(app,on)
  local p=app:r(L.STOP)
  if on then  -- a plain RAM mark (see py)
    local f=io.open(p,'wb')
    if f then f:write('1\n');f:close() end
  else os.remove(p) end
end
local function spawn(app,token)
  local argv=app:self_argv()
  argv[#argv+1]='loss-probe';argv[#argv+1]=token
  local root=app.root or ''
  if root~='' then return (pcall(E.write_json,root..'/loss-spawned.json',argv,false)) end  -- tests (see py)
  local q={}
  for i,x in ipairs(argv) do q[i]=qsh(x) end
  local rc=os.execute(table.concat(q,' ')..' </dev/null >/dev/null 2>&1 &')  -- like tput-fetch: the module's own process in the background
  return rc==0 or rc==true
end

local function step(app,model,st,wan,now)
  local m=mem(app,now)
  local busy=L.busy(st,connecting(app))
  if m.run~=nil then
    local doc=doc_of(app)
    local how=L.ended(doc,m.run,m.t0,now)
    if how==nil then
      if busy and not m.told then stop_file(app,true);m.told=true end  -- a walk began (see py)
      return
    end
    if how=='lost' then
      app:say(C('OWN-LOSS-HELPER'),{{'why','lost'},{'token',m.run},{'s',math.floor(math.max(0,now-m.t0))}})
    else
      local bar=setting(app,'loss_bad')
      local sm=L.summary(doc,m.run,bar)
      app:say(C('OWN-LOSS-ROUND'),{{'n',sm.n},{'bad',sm.bad},{'worst',sm.worst},{'best_ms',sm.best_ms},{'why',how},{'bar',bar},
        {'s',math.floor(math.max(0,now-m.t0))}})
    end
    m.run=nil;m.told=false
  end
  if exists(app:r('loss.now')) then  -- a12-117: the page asked for a round now (see py)
    os.remove(app:r('loss.now'))
    local ev=setting(app,'loss_every')
    if m.run==nil and type(ev)=='number' and ev>0 then m.last=now-ev-1 end
  end
  if not app.daemon or not L.due(m,now,setting(app,'loss_every'),busy,wan) then return end
  if #L.targets(model)==0 then m.last=now;return end  -- nothing to measure: look again after loss_every (see py)
  local token=string.format('%d',math.floor(math.max(0,now)))
  stop_file(app,false)
  m.last,m.t0=now,now
  local ok,started=pcall(spawn,app,token)
  if ok and started then m.run=token
  else app:say(C('OWN-LOSS-HELPER'),{{'why','start'},{'token',token},{'s',0}}) end
end

function M.step(app,model,st,wan,now)
  local ok,err=pcall(step,app,model,st,wan,now)
  if not ok then app:event('loss-step '..tostring(err):sub(1,80)) end
end

function M.stop(app)
  pcall(function()
    local m=app.loss_mem
    if type(m)=='table' and m.run~=nil then stop_file(app,true);m.run=nil;m.told=false end
  end)
end

function M.run(app,token)
  if not L.token_ok(token) then return 0 end
  local mdl=app:model() or {}
  local old=doc_of(app)
  local cur0=(type(old)=='table' and type(old.cur)=='number' and old.cur>=0 and old.cur==math.floor(old.cur)) and old.cur or 0
  local hosts=L.targets(mdl,cur0)
  local allh=L.all_targets(mdl)
  local inh={}
  for _,h in ipairs(allh) do inh[h]=true end
  local keep={}
  for h,v in pairs(L.table(old)) do if inh[h] then keep[h]=v end end
  local doc={run=token,t0=app.ctx:clock(),hosts=keep,cur=cur0,total=#allh,win=#hosts,done=0}  -- review A06 / round 2 (see py)
  E.write_json(app:r(L.FILE),doc,false)
  local n,stopped,attempted=0,false,0
  for _,b in ipairs(L.batches(hosts)) do
    if exists(app:r(L.STOP)) then stopped=true;break end
    local cur=doc_of(app)  -- a12-116 (review B LOW-2): a newer round owns loss.json - this one ends (see py)
    if type(cur)=='table' and cur.run~=token then return n end
    local a=L.argv(b)
    if a~=nil then
      local _rc,out=app.ctx:run(a,nil,nil,L.TIMEOUT_S)
      local cur2=doc_of(app)  -- Nano a116 X1 (see py)
      if type(cur2)=='table' and cur2.run~=token then return n end
      local got=L.parse(out,b)
      for _ in pairs(got) do n=n+1 end
      attempted=attempted+#b
      doc=L.merge(doc,got,app.ctx:clock(),L.pair_s(setting(app,'loss_every'),#allh))
      doc.cur=L.advance(mdl,cur0,attempted);doc.done=attempted
      E.write_json(app:r(L.FILE),doc,false)
    end
  end
  doc['end']=app.ctx:clock()
  if stopped then doc.stopped=true end
  E.write_json(app:r(L.FILE),doc,false)
  return n
end

return M
