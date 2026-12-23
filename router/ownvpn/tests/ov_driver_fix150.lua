-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-150: the Lua twin of test_ov_fix150. usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix150.lua <lua dir> <op> <file> -> one JSON line per input line
--   replay  {fn, args}: a call recorded in the Python world -> {r = its result} (several results: a list) | {err}
--   judge   {evs, texts, scripts}: ov_judge.judge / web_parse / web_script
--   order   {conf, ram, model}: the real App:cmd_tick -> the probes the controller gets when the executor answers for its members
local dir,op,file=arg[1],arg[2],arg[3]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function nul(v) if v==nil then return json.null end return v end
local OPS={}
function OPS.replay(c)
  local m,n=string.match(c.fn,'^([%w_]+)%.([%w_]+)$')
  local a={}
  for i=1,#c.args do a[i]=strip(c.args[i]) end
  local r={pcall(require(m)[n],unpack(a,1,#c.args))}
  if not r[1] then return {err=tostring(r[2])} end
  if #r<=2 then return {r=nul(r[2])} end
  local o={}
  for i=2,#r do o[i-1]=nul(r[i]) end
  return {r=o}
end
function OPS.judge(c)
  c=strip(c)
  local J,o=require('ov_judge'),{judged={},parsed={},scripts={}}
  for i,e in ipairs(c.evs or {}) do local j=J.judge(e);o.judged[i]={j.verdict,j.why,j.need_sites} end
  for i,t in ipairs(c.texts or {}) do o.parsed[i]=nul(J.web_parse(t)) end
  for i,a in ipairs(c.scripts or {}) do o.scripts[i]=nul(J.web_script('ovw1',5358,nil,nil,nil,a)) end
  return o
end
local function app_of(c)
  local app=dofile(dir..'/ov_main.lua').new(c.conf,c.ram,function() end)
  app.say=function() end
  app.ctx.clock=function() return 1000 end
  app.ctx.wall=function() return 1.8e9 end
  app.ctx.sleep=function() end
  app.ctx.run=function() return 0,'','' end
  return app
end
function OPS.order(c)
  c=strip(c)
  local app,code,seen=app_of(c),require('ov_codes').code,nil
  local seen_k={code=code('OWN-PLAN-NOOP'),observed={links={},peers={},routes={},rules={},blackholes={},nft_present=true,nft=''},handshakes={}}
  for k,v in pairs({mode='on',mode_allowed={ok=true,bad=false},fw_backend='nft',settings_changed=false,lanes_sync={},probe_many={},wan_up=true,
    clock_synced=true,converge={phase='COMMITTED'},kernel=seen_k}) do app[k]=function() return v end end
  for _,k in ipairs({'own_sync','tick_gate','dns_ensure'}) do app[k]=function() end end
  app.own_purge=function(_,m) return m end
  app.tick_guard=function() return seen_k,false end
  app.run_action=function(_,_,_,st) return st end
  app.ovpn_settle=function(_,st) return st end
  app.ovpn_probe=function(_,m)
    local o={}
    for _,e in ipairs(require('ov_mode').ovpn_members(m)) do o[e.id]={ok=true} end
    return o
  end
  require('ov_provctl').decide_providers=function(_,st,pr) seen=pr;return {['do']='none',code=code('OWN-PLAN-NOOP'),all_dead=false},st end
  app:cmd_tick()
  local o={}
  for k,v in pairs(seen) do o[k]={v.ok==true,v.gen} end
  return o
end
--   move    {conf, ram, model, acts}: the real App:prov_move -> per act the devices whose handshake is not waited for
function OPS.move(c)
  c=strip(c)
  local app,o=app_of(c),{}
  app.save_model=function() end
  app.want=function() return {} end
  for i,act in ipairs(c.acts) do
    app.converge=function(_,_,_,_,_,adevs) o[i]=adevs;return {phase='COMMITTED'} end
    app:prov_move(c.model,act,{},1000,{})
  end
  return o
end
--   attach  {conf, ram, model, sts}: the real App:prov_attach -> per state the server the reserve tunnel t3 waits on
function OPS.attach(c)
  c=strip(c)
  local app,o=app_of(c),{}
  for i,st in ipairs(c.sts) do
    for _,t in ipairs((app:prov_attach(c.model,c.model,st)).tunnels) do if t.id=='t3' then o[i]=t.active end end
  end
  return o
end
--   switch  {conf, ram, steps}: the real App:cmd_switch, an older owner walk waiting before each -> [code, the held member, the walk still waits]
function OPS.switch(c)
  c=strip(c)
  local app,o,E=app_of(c),{},require('ov_exec')
  app.say=function(_,code) return code end
  for i,x in ipairs(c.steps) do
    E.write_json(c.ram..'/owner-walk.json',{tunnel='v1'},false)
    local code=app:cmd_switch(x[1],x[2])
    o[i]={code,(E.read_json(c.conf..'/manual.json') or {}).c1 or '-',E.read_json(c.ram..'/owner-walk.json')~=nil}
  end
  return o
end
--   pick    {conf, ram, steps}: the real App:server_now on hosts of v1 -> [code, the tunnel of the waiting walk, the queued host]
function OPS.pick(c)
  c=strip(c)
  local app,o,E=app_of(c),{},require('ov_exec')
  app.say=function(_,code) return code end
  app.lock=function() return true end
  app.unlock=function() end
  for i,sid in ipairs(c.steps) do
    local code=app:server_now('v1',sid)
    o[i]={code,(E.read_json(c.ram..'/owner-walk.json') or {}).tunnel or '-',(E.read_json(c.ram..'/'..app.OWNER_PICK) or {}).server}
  end
  return o
end
--   strip   {t}: ov_exec's strip of a just decoded tree = the copying one
function OPS.strip(c)
  local E=require('ov_exec')
  local function ser(v)
    if type(v)~='table' then return type(v)..tostring(v) end
    local o={}
    for k,x in pairs(v) do o[#o+1]=tostring(k)..'='..ser(x) end
    table.sort(o)
    return '{'..table.concat(o,',')..'}'..#v
  end
  local s=json.encode(c)
  return ser(E.strip(json.decode(s)))==ser(E._strip_own(json.decode(s)))
end
--   oom     {paths}: App.oom_protect
function OPS.oom(c)
  local o,A={},dofile(dir..'/ov_main.lua').App
  for i,p in ipairs(c.paths) do o[i]=A.oom_protect(p) end
  return o
end
for line in io.lines(file) do io.write(json.encode(OPS[op](json.decode(line))),'\n') end
