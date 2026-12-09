-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 shadow: the DAEMON side of the detector science shadow (ov_shadow = the pure part). Python twin:
-- py/ov_shadowd.py (the reference: read its header - the tick after decide, the files, the request of the page, the CPU guard, the RPC
-- and the status). ov_main calls only these functions (minimal wiring). The App's own state: app.shadow_mem; App.SHADOW_TIMER (tests)
-- replaces the CPU timer (os.clock).
--   M.tick(app,probes,act,now,cfg,wan,late) M.get(app) M.request(app,secs,stop) M.status(app,st) M.on(app) M.nd(app)
local SH=require('ov_shadow')
local E=require('ov_exec')
local codes=require('ov_codes')
local json=require('cjson')
local M={}
M.SETTINGS={shadow=1,shadow_days=SH.DAYS[3]}
M.MIN={shadow_days=SH.DAYS[1]}
M.MAX={shadow=1,shadow_days=SH.DAYS[2]}
M.KEYS={'shadow','shadow_days'}
M.REQ='shadow-req.json'
M.BRIEF='shadow-brief.json'
M.REQ_AGE=120
M.BRIEF_EVERY=300
local function C(k) return codes.code(k) end
local function isnum(v) return type(v)=='number' and v==v end
local function exists(path) local f=io.open(path,'r');if f then f:close();return true end;return false end
local function nul(v) if v==nil then return json.null end;return v end

function M.on(app) return app.settings.shadow~=0 end
function M.nd(app) return SH.days(app.settings.shadow_days) end
local function wall(app) local w=app.ctx:wall();if isnum(w) and w>0 then return w end;return 0 end
local function timer(app) if type(app.SHADOW_TIMER)=='function' then return app.SHADOW_TIMER() end;return os.clock() end

local function load(app)
  local bad=false
  for _,path in ipairs({app:r(SH.FILE),app:p(SH.FILE)}) do
    if exists(path) then
      local raw=E.read_json(path)
      local store,good=SH.clean(raw)
      if good and raw~=nil and raw~=false then return store,bad end
      app:say(C('OWN-SHADOW-STORE-BAD'),{{'file',path}})
      bad=true
    end
  end
  return (SH.clean(nil)),bad
end

local function mem(app)
  local m=app.shadow_mem
  if type(m)~='table' then
    local store,bad=load(app)
    m={sh=SH.new(),store=store,force=bad,cost=nil,paused=nil,flash_t=nil,dirty=false,brief_t=nil,off_said=false}
    app.shadow_mem=m
  end
  return m
end

local function brief(m)
  local run=m.store.run
  return {k=m.store.k,run=nul(type(run)=='table' and run['end'] or nil),paused=nul(m.paused),cost=nul(m.cost)}
end

local function write(app,m,now,flash)
  E.write_json(app:r(SH.FILE),m.store,false)
  E.write_json(app:r(M.BRIEF),brief(m),false)
  m.brief_t=now
  m.dirty=true
  if flash or m.flash_t==nil or now-m.flash_t>=SH.FLASH_EVERY then
    if pcall(E.write_json,app:p(SH.FILE),m.store,true) then m.flash_t=now;m.dirty=false end
  end
end

local function take_req(app,m,w)
  local path=app:r(M.REQ)
  if not exists(path) then return false end
  local req=E.read_json(path)
  os.remove(path)
  if type(req)~='table' or not isnum(req.t) or w-req.t<0 or w-req.t>M.REQ_AGE then return false end
  if req.stop==1 then
    local run=SH.run_stop(m.store,w,'owner')
    if run~=nil then app:say(C('OWN-SHADOW-RUN-DONE'),SH.run_fields(run)) end
    return run~=nil
  end
  local run=SH.run_start(m.store,w,req.run,req.by)
  local last=m.store.last
  if type(last)=='table' and last.stop=='restart' and last.at==run.t0 then app:say(C('OWN-SHADOW-RUN-DONE'),SH.run_fields(last)) end
  app:say(C('OWN-SHADOW-RUN-START'),{{'seconds',run.secs},{'by',run.by}})
  return true
end

local function tick(app,probes,act,now,cfg,wan,late)
  local m=mem(app)
  local w=wall(app)
  if not M.on(app) then
    if not m.off_said and type(m.store.run)=='table' then
      app:say(C('OWN-SHADOW-RUN-DONE'),SH.run_fields(SH.run_stop(m.store,w,'off')))
      write(app,m,now,true)
    end
    m.off_said=true
    m.sh=SH.new()
    return
  end
  m.off_said=false
  if m.paused~=nil then
    if now<m.paused then return end
    m.paused=nil;m.cost=nil;m.sh=SH.new()
  end
  local t0=timer(app)
  local changed=take_req(app,m,w) or m.force  -- a damaged copy was replaced: written again at once (see py)
  m.force=false
  local need=type(cfg)=='table' and cfg.fails_needed or nil
  local dead={}
  for _,d in ipairs(type(act)=='table' and act.dead_now or {}) do if type(d)=='table' then dead[#dead+1]=d.tunnel end end
  local evs,nv
  m.sh,evs,nv=SH.step(m.sh,now,probes,dead,need,wan==false or late==true)
  local n=M.nd(app)
  changed=SH.observe(m.store,w,n) or changed
  changed=SH.add(m.store,w,evs,nv,n) or changed
  local fin=SH.run_due(m.store,w)
  if fin~=nil then app:say(C('OWN-SHADOW-RUN-DONE'),SH.run_fields(fin)) end
  local us=math.floor((timer(app)-t0)*1000000)
  local over
  m.cost,over=SH.cost_add(m.cost,us)
  if over then
    m.paused=now+SH.PAUSE
    app:say(C('OWN-SHADOW-PAUSED'),{{'avg_us',m.cost.avg},{'max_us',m.cost.max},{'seconds',SH.PAUSE}})
    changed=true
  end
  if changed or fin~=nil then write(app,m,now,fin~=nil)
  elseif m.brief_t==nil or now-m.brief_t>=M.BRIEF_EVERY then
    E.write_json(app:r(M.BRIEF),brief(m),false)
    m.brief_t=now
    if m.dirty and (m.flash_t==nil or now-m.flash_t>=SH.FLASH_EVERY) then write(app,m,now,true) end
  end
end

function M.tick(app,probes,act,now,cfg,wan,late)
  local ok,err=pcall(tick,app,probes,act,now,cfg,wan,late)  -- never raises (see py); the last failure kept for the tests
  if not ok then app.shadow_err=tostring(err) end
end

local function read_store(app)
  for _,path in ipairs({app:r(SH.FILE),app:p(SH.FILE)}) do
    local raw=E.read_json(path)
    if raw~=nil and raw~=false then return (SH.clean(raw)) end  -- a damaged copy: the next one (see py)
  end
  return (SH.clean(nil))
end
local function read_brief(app)
  local b=E.read_json(app:r(M.BRIEF))
  if type(b)=='table' then return b end
  return {}
end

function M.get(app)
  local b=read_brief(app)
  return {done=true,code=json.null,why=json.null,
    shadow=SH.view(read_store(app),wall(app),M.on(app),M.nd(app),type(b.cost)=='table' and b.cost or nil,b.paused)}
end

function M.request(app,secs,stop)
  if app:mode()~='on' then return {done=false,code=json.null,why='mode'} end
  if not M.on(app) then return {done=false,code=json.null,why='off'} end
  local w=wall(app)
  if stop then E.write_json(app:r(M.REQ),{stop=1,t=w},false)
  else E.write_json(app:r(M.REQ),{run=SH.run_secs(secs),by='owner',t=w},false) end
  return {done=true,code=json.null,why=json.null,secs=stop and json.null or SH.run_secs(secs)}
end

function M.status(app,st)
  local b=read_brief(app)
  st.shadow={on=M.on(app),days=M.nd(app),k=isnum(b.k) and b.k or 0,run=nul(isnum(b.run) and b.run or nil),
    paused=nul(isnum(b.paused) and b.paused or nil),cost=nul(type(b.cost)=='table' and b.cost or nil)}
  if type(st.settings)=='table' then
    st.settings.shadow=M.on(app) and 1 or 0
    st.settings.shadow_days=M.nd(app)
  end
end

return M
