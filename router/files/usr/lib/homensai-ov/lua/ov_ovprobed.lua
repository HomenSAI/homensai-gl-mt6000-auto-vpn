-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 ovprobe: the DAEMON side of the OpenVPN liveness probe without a login. Python twin: py/ov_ovprobed.py (the
-- reference: read its header - the facts before the controller, the step after the tick, the calibration on VPN-OWN-290 ok=true, the
-- stop with the mode, the status). The crypto lives ONLY in the python3 helper (py/ov_ovprobe.py): this side plans the batch (ov_ovprobe),
-- writes the spec 0600 into the 0700 RAM dir, starts the helper in the background and reads its lines. The App's own state:
-- app.ovprobe_mem; App.OVPROBE_CMD (tests: a fake helper command line) replaces 'python3 /usr/lib/homensai-ov/py/ov_ovprobe.py'.
--   M.facts(app,model,facts,now) M.step(app,model,facts,wan,now) M.login(app,code,fields) M.stop(app) M.status(app,st,model)
local OP=require('ov_ovprobe')
local E=require('ov_exec')
local codes=require('ov_codes')
local json=require('cjson')
local M={}
M.SETTINGS={ovpn_probe=OP.SETTINGS.ovpn_probe,ovpn_probe_fresh=OP.SETTINGS.ovpn_probe_fresh,ovpn_probe_every=OP.SETTINGS.ovpn_probe_every}
M.MIN={};M.MAX={}
for k,b in pairs(OP.BOUNDS) do M.MIN[k]=b[1];M.MAX[k]=b[2] end
M.KEYS={'ovpn_probe','ovpn_probe_fresh','ovpn_probe_every'}
M.FILE='ovprobe.json'
M.DIR='ovprobe'
M.HELPER='/usr/lib/homensai-ov/py/ov_ovprobe.py'
M.PY='/usr/bin/python3'
M.REQ_MAX=64
local function C(k) return codes.code(k) end
local function exists(path) local f=io.open(path,'r');if f then f:close();return true end;return false end
local function shq(a)
  if type(a)~='string' or string.find(a,"[%z\n']") then error('ov_ovprobed: unsafe argument',0) end
  return "'"..a.."'"
end
local function sh(cmd) local r=os.execute(cmd);return r==0 or r==true end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end

local function mem(app)
  local m=app.ovprobe_mem
  if type(m)~='table' then
    local ps=E.read_json(app:r(M.FILE))
    m={ps=type(ps)=='table' and ps or {},run=nil,req={},keysaid={}}
    app.ovprobe_mem=m
  end
  return m
end
local function save(app,m) E.write_json(app:r(M.FILE),m.ps,false) end
-- O20 (136 review): each run has its own spec/out (the run id = the start time in ms) and helper.pid {pid,spec,out} names the running
-- helper: after a daemon restart (m.run=nil) a helper of the old daemon (up to RUN_MAX) is killed and its files removed (orphan) before
-- a new one starts - never two helpers writing one out.jsonl, never a double probe stream
local function files(app,id)
  local d=app:r(M.DIR)
  local x=id and ('.'..id) or ''
  return d,d..'/spec'..x..'.json',d..'/out'..x..'.jsonl',d..'/helper.pid'
end
local function run_id(now) return string.format('%.0f',math.floor(math.max(0,tonumber(now) or 0)*1000)) end

local function orphan(app,m)
  if m.orphan then return end
  m.orphan=true
  local d,_sp,_out,pf=files(app)
  local o=E.read_json(pf)
  if type(o)=='table' then
    local pid,spec=tonumber(o.pid),o.spec
    if pid and pid>1 and pid==math.floor(pid) and type(spec)=='string' and spec~='' then
      local f=io.open('/proc/'..string.format('%d',pid)..'/cmdline','rb')
      local c=''
      if f then c=f:read('*a') or '';f:close() end
      if string.find(c,spec,1,true) then  -- only our helper (its --spec path), never a recycled pid
        os.execute('kill -9 '..string.format('%d',pid)..' >/dev/null 2>&1')
        app:event('ovprobe-orphan killed '..string.format('%d',pid))
      end
    end
    for _,p in ipairs({o.spec,o.out}) do if type(p)=='string' and string.sub(p,1,#d+1)==d..'/' then os.remove(p) end end
  end
  os.remove(pf)
end

local function spawn(app,spec,id)
  local d,sp,out,pf=files(app,id)
  if not sh('umask 077 && mkdir -p '..shq(d)..' && chmod 700 '..shq(d)..' && rm -f '..shq(sp)..' && : > '..shq(sp)..' && chmod 600 '..shq(sp)) then
    os.remove(sp);return nil,'write'
  end
  local f=io.open(sp,'wb')
  if not f then os.remove(sp);return nil,'write' end
  local okw=f:write(json.encode(spec))
  f:close()
  if not okw then os.remove(sp);return nil,'write' end
  local cmd=app.OVPROBE_CMD or (((exists(M.PY) and M.PY) or 'python3')..' '..shq(M.HELPER))
  local p=io.popen(cmd..' --spec '..shq(sp)..' >'..shq(out)..' 2>/dev/null </dev/null & echo $!')
  if not p then os.remove(sp);return nil,'start' end
  local s=p:read('*a') or ''
  p:close()
  local pid=tonumber(s:match('(%d+)'))
  if not pid or pid<=1 then os.remove(sp);return nil,'start' end
  pcall(E.write_json,pf,{pid=pid,spec=sp,out=out},false)
  return {pid=pid},nil
end

local function running(run)  -- the helper's process is gone = ended (its parent shell is gone: init reaps it)
  local f=io.open('/proc/'..run.h.pid..'/stat','r')
  if not f then return false end
  local s=f:read('*l') or ''
  f:close()
  return not s:match('^%d+ %b() Z')
end
local function kill(run) os.execute('kill '..tostring(math.floor(run.h.pid))..' >/dev/null 2>&1') end

local function lines(app,id)
  local _d,_sp,out=files(app,id)
  local res,done={},false
  local f=io.open(out,'rb')
  if not f then return res,done end
  local data=f:read(262144) or ''
  f:close()
  for ln in string.gmatch(data,'[^\n]+') do
    local ok,x=pcall(json.decode,ln)
    if ok and type(x)=='table' then
      for k,v in pairs(x) do if v==json.null then x[k]=nil end end
      if x.done~=nil then done=true elseif type(x.ip)=='string' then res[#res+1]=x end
    end
  end
  return res,done
end

local function finish(app,m,now,why,rc)
  local run=m.run
  m.run=nil
  local res,done=lines(app,run.id)
  local _d,sp,out,pf=files(app,run.id)
  os.remove(sp);os.remove(out);os.remove(pf)
  local ps,sm=OP.absorb(m.ps,res,run.t0,now)
  if done and why==nil then
    ps.fail={}
  else
    local first
    ps,first=OP.failed(ps,now)
    if first then app:say(C('OWN-OVPN-PROBE-HELPER'),{{'why',why or 'exit'},{'rc',rc}}) end
  end
  m.ps=ps
  if sm.n>0 then
    local f={{'n',sm.n},{'alive',sm.alive},{'dead',sm.dead},{'refused',sm.refused},{'other',sm.other},{'why',table.concat(run.why,',')},
      {'ms',math.floor(math.max(0,now-run.t0)*1000)}}
    if #sm.cal_ok>0 then f[#f+1]={'cal_ok',table.concat(sm.cal_ok,',')} end
    app:say(C('OWN-OVPN-PROBE'),f)
  end
  for _,tid in ipairs(sm.cal_bad) do
    local st=nil
    for _,r in ipairs(res) do if r.why=='cal' and r.tunnel==tid then st=r.state;break end end
    app:say(C('OWN-OVPN-PROBE-CAL-BAD'),{{'tunnel',tid},{'state',st}})
  end
  save(app,m)
end

local function reap(app,m,now)
  local run=m.run
  if run==nil then return end
  if run.h.poll~=nil then  -- a test's fake handle (see py _poll)
    local rc=run.h.poll()
    if rc==nil then
      if now-run.t0>=OP.RUN_MAX then if run.h.kill then run.h.kill() end;finish(app,m,now,'timeout') end
      return
    end
    if rc==0 then finish(app,m,now) else finish(app,m,now,'exit',rc) end
    return
  end
  if running(run) then
    if now-run.t0>=OP.RUN_MAX then kill(run);finish(app,m,now,'timeout') end
    return
  end
  finish(app,m,now)  -- the exit code is not known here: the 'done' line decides (no line = why exit)
end

function M.facts(app,model,facts,now)
  facts.ovprobe,facts.ovprobe_on,facts.ovprobe_cal={},false,{}
  facts.ovprobe_fresh=OP.cfg_of(app.settings).ovpn_probe_fresh
  facts.ovprobe_req={}
  local ok,err=pcall(function()
    local m=mem(app)
    if app.daemon then orphan(app,m);reap(app,m,now) end
    local f,on,cal=OP.facts_of(m.ps,OP.targets(model),app.settings)
    facts.ovprobe,facts.ovprobe_on,facts.ovprobe_cal=f,on,cal
  end)
  if not ok then app:event('ovprobe-facts '..tostring(err):sub(1,80)) end
end

local function busy_of(app)
  local busy,connecting={},false
  for _,t in pairs(app.ov or {}) do
    if t.job~=nil then connecting=true end
    local srv=(type(t.entry)=='table' and t.entry.servers) or {}
    local i=t.idx
    if t.dev~=nil and type(i)=='number' and i>=0 and i<#srv and type(srv[i+1])=='table' then busy[#busy+1]=srv[i+1].host end
  end
  return busy,connecting
end

local function step(app,model,facts,wan,now)
  local m=mem(app)
  local tg=OP.targets(model)
  local known={}
  for _,t in ipairs(tg) do known[t.ip]=true end
  for _,ip in ipairs(type(facts.ovprobe_req)=='table' and facts.ovprobe_req or {}) do
    if type(ip)=='string' and known[ip] and not contains(m.req,ip) then m.req[#m.req+1]=ip end
  end
  local req={}
  for _,ip in ipairs(m.req) do if known[ip] then req[#req+1]=ip end end
  while #req>M.REQ_MAX do table.remove(req,1) end
  m.req=req
  if not app.daemon or m.run~=nil or wan==false then return end
  orphan(app,m)
  local busy,connecting=busy_of(app)
  local jobs,ps=OP.plan(m.ps,tg,m.req,busy,now,app.settings,not connecting)
  if #jobs==0 then return end
  m.ps=ps
  local planned={}
  for _,j in ipairs(jobs) do planned[j.ip]=true end
  local left={}
  for _,ip in ipairs(m.req) do if not planned[ip] then left[#left+1]=ip end end
  m.req=left
  local spec,missing=OP.spec_of(jobs,model,app.ctx.secrets,app.settings)
  for _,tid in ipairs(missing) do
    if not contains(m.keysaid,tid) then
      m.keysaid[#m.keysaid+1]=tid
      app:say(C('OWN-OVPN-PROBE-HELPER'),{{'why','key'},{'tunnel',tid}})
    end
  end
  if #spec.jobs==0 then save(app,m);return end
  local seen,why={},{}
  for _,j in ipairs(spec.jobs) do if not seen[j.why] then seen[j.why]=true;why[#why+1]=j.why end end
  table.sort(why)
  local id=run_id(now)
  local h,bad=spawn(app,spec,id)
  spec.keys=nil  -- the static keys leave this table (the helper has its own copy)
  if h==nil then
    local first
    m.ps,first=OP.failed(m.ps,now)
    if first then app:say(C('OWN-OVPN-PROBE-HELPER'),{{'why',bad},{'rc',nil}}) end
    save(app,m)
    return
  end
  m.run={h=h,t0=now,why=why,id=id}
  save(app,m)
end

function M.step(app,model,facts,wan,now)
  local ok,err=pcall(step,app,model,facts,wan,now)
  if not ok then app:event('ovprobe-step '..tostring(err):sub(1,80)) end
end

function M.login(app,code,fields)
  pcall(function()
    if code~=C('OWN-OVPN-HOST-TRY') or type(fields)~='table' or fields.ok~=true then return end
    local m=mem(app)
    m.ps=OP.cal_ask(m.ps,fields.tunnel,fields.addr)
  end)
end

function M.stop(app)
  local m=app.ovprobe_mem
  if type(m)~='table' or m.run==nil then return end
  if m.run.h.kill then m.run.h.kill() elseif m.run.h.pid then kill(m.run) end
  local id=m.run.id
  m.run=nil
  local _d,sp,out,pf=files(app,id)
  os.remove(sp);os.remove(out);os.remove(pf)
end

function M.status(app,st,model)
  local ok,v=pcall(function()
    local ps=E.read_json(app:r(M.FILE))
    local mdl=type(model)=='table' and model or (app:model() or {})
    return OP.view(type(ps)=='table' and ps or {},OP.targets(mdl),app.ctx:clock(),app.settings)
  end)
  st.ovprobe=ok and v or json.null
  if type(st.settings)=='table' then
    for _,k in ipairs(M.KEYS) do
      local v2=app.settings[k]
      if v2==nil then v2=M.SETTINGS[k] end
      st.settings[k]=v2
    end
  end
end

return M
