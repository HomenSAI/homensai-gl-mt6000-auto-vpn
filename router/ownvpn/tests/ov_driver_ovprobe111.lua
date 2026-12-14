-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 ovprobe: the Lua side of test_ov_ovprobe111.py (the daemon glue ov_ovprobed through a minimal app with the REAL python3 helper
-- against the test's loopback OpenVPN servers). One JSON case on stdin -> one JSON answer on stdout.
--   {ram, model, secrets, settings, cmd, ops: [{op='facts'|'step'|'wait'|'login'|'stop'|'restart'|'old_alive'|'files', now, wan, req, fields}]}
--   -> {out: [...], lines}
-- usage: lua5.1 ov_driver_ovprobe111.lua <dir of the module's lua files>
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
local c=strip(json.decode(io.read('*a')))
local OPD=require('ov_ovprobed')
local app={ram=c.ram,daemon=true,ov={},ctx={secrets=c.secrets or {}},lines={},OVPROBE_CMD=c.cmd,now=0}
app.settings={}
for k,v in pairs(OPD.SETTINGS) do app.settings[k]=v end
for k,v in pairs(c.settings or {}) do app.settings[k]=v end
function app:r(n) return self.ram..'/'..n end
function app:p(n) return self.ram..'/'..n end
function app:say(code,fields)
  local f={}
  for _,p in ipairs(fields or {}) do f[#f+1]={p[1],p[2]==nil and json.null or p[2]} end
  self.lines[#self.lines+1]={code,f}
  return code
end
function app:event(l) end
function app.ctx:clock() return app.now end
function app:model() return c.model end
local function alive(pid)
  local f=io.open('/proc/'..pid..'/stat','r')
  if not f then return false end
  local s=f:read('*l') or ''
  f:close()
  return not s:match('^%d+ %b() Z')
end
local out={}
for _,o in ipairs(c.ops) do
  if o.now~=nil then app.now=o.now end
  if o.op=='facts' then
    local f={}
    OPD.facts(app,c.model,f,app.now)
    out[#out+1]={ovprobe=f.ovprobe,on=f.ovprobe_on,cal=f.ovprobe_cal,fresh=f.ovprobe_fresh}
    if o.req then for _,ip in ipairs(o.req) do f.ovprobe_req[#f.ovprobe_req+1]=ip end end
    app.last_facts=f
  elseif o.op=='step' then
    local f=app.last_facts or {ovprobe_req={}}
    local wan=o.wan
    if wan==nil then wan=true end
    OPD.step(app,c.model,f,wan,app.now)
    local m=app.ovprobe_mem
    local jobs={}
    out[#out+1]={running=(m~=nil and m.run~=nil),why=(m~=nil and m.run~=nil) and m.run.why or json.null}
  elseif o.op=='wait' then
    local m=app.ovprobe_mem
    local n=0
    while m and m.run and m.run.h.pid and alive(m.run.h.pid) and n<200 do os.execute('sleep 0.1');n=n+1 end
    out[#out+1]=true
  elseif o.op=='login' then
    OPD.login(app,o.code,o.fields)
    out[#out+1]=app.ovprobe_mem and app.ovprobe_mem.ps.calq or json.null
  elseif o.op=='stop' then
    OPD.stop(app)
    out[#out+1]=true
  elseif o.op=='restart' then  -- O20: the daemon restarts (its memory is gone, the old helper may still run)
    local m=app.ovprobe_mem
    app.old=(m and m.run) and m.run.h.pid or nil
    app.ovprobe_mem=nil
    out[#out+1]=true
  elseif o.op=='old_alive' then
    local n=0
    while app.old and alive(app.old) and n<20 do os.execute('sleep 0.1');n=n+1 end
    out[#out+1]=(app.old~=nil and alive(app.old))
  elseif o.op=='files' then
    local l={}
    local p=io.popen("ls -A '"..c.ram.."/ovprobe' 2>/dev/null")
    for n in p:lines() do l[#l+1]=(string.gsub(n,'%.%d+%.','.<id>.')) end
    p:close()
    table.sort(l)
    out[#out+1]=table.concat(l,' ')  -- a string: cjson writes an empty table as {} (Python: [])
  end
end
print(json.encode({out=out,lines=app.lines}))
