-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-131: the Lua twin of test_ov_ownerwalk131 (App:owner_walk_start / owner_walk_step). stdin {conf, ram, model, steps, start};
-- stdout one JSON line {rows, manual}. usage: OV_MAIN_LIB=1 lua5.1 ov_driver_ownerwalk131.lua <dir of the module's lua files>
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
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local said={}
local fail_log
local a=A.new(case.conf,case.ram,function(line)
  if fail_log then error('injected log sink failure') end
  said[#said+1]=line
end)
a.ctx.clock=function() return case.start end
local manual={}
a.set_manual=function(_,model,cid,tid) manual[#manual+1]={cid,tid} end
local function copy(x) return json.decode(json.encode(x)) end
local function exists(p) local f=io.open(p,'r');if f then f:close();return true end;return false end
local function arr(t) if #t==0 then return setmetatable({},{__jsontype='array'}) end;return t end
local rows={}
rows[1]={a:owner_walk_start(copy(case.model),'t1','s1'),said}
for _,s in ipairs(case.steps) do
  said={}
  fail_log=s.fail_log
  local m=copy(case.model)
  m.tunnels[1].active=s.active
  m.channels[1].active=s.carrier or 'v1'
  local st={pending={},blocked={}}
  if s.pending then st.pending.t1={'server',s.active,0,0,0} end
  for _,x in ipairs(s.blocked) do st.blocked[x]=s.now+600 end
  local r=a:owner_walk_step(m,m,st,{t1={ok=s.ok}},s.now,s.wan_down==true)
  local out=json.null
  if r~=nil then
    out={['do']=r['do'] or json.null,tunnel=r.tunnel or json.null,server=r.server or json.null,channel=r.channel or json.null,
      from=r.from or json.null,code=r.code or json.null}
  end
  rows[#rows+1]={out,#said>0 and said or json.decode('[]'),exists(case.ram..'/owner-walk.json')}
end
io.write(json.encode({rows=rows,manual=#manual>0 and manual or json.decode('[]')}),'\n')
