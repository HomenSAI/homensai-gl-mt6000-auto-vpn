-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-158 neuro: the Lua side of test_ov_neurod.py. argv = lua dir, conf, ram; stdin = the steps; stdout = {pend,queue,gen,learned,student,saved}
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local D=require('ov_neurod')
local wall,boot=1798000000,'abcdef12-3456'
local START,view=D.START,nil
D.START=nil
local App={settings={},ctx={boot_id=function() return boot end,wall=function() return wall end}};App.__index=App
function App:p(n) return arg[2]..'/'..n end
function App:r(n) return arg[3]..'/'..n end
function App:self_argv() return {'me'} end
App.root=arg[3]  -- a test: a process is only noted, `proc` plays it
local hold=false
local function proc(app)
  local mark=arg[3]..'/neuro-save-spawned.json'
  local f=io.open(mark,'rb')
  if f and not hold then f:close();os.remove(mark);D.save_run(app) elseif f then f:close() end
end
local app=setmetatable({},App)
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function un(v) if v==json.null then return nil end;return v end
for _,s in ipairs(json.decode(io.read('*a'))) do
  if s[1]=='start' then D.probe_start(app,s[2],s[3],s[4],un(s[5]))
  elseif s[1]=='heard' then D.heard(app,un(s[2]),s[3])
  elseif s[1]=='end' then D.probe_end(app,un(s[2]),s[3])
  elseif s[1]=='watch' then  -- {obs, model, act, probes, peers, wan, now}
    local a=strip(s[2])
    app.nl_obs=a.obs
    D.watch(app,a.model,{},a.act,a.probes,a.peers,a.wan,a.now)
  elseif s[1]=='save' then D.save_run(app)
  elseif s[1]=='hold' then hold=s[2]
  elseif s[1]=='unmark' then os.remove(app:r('neuro-save-spawned.json'))
  elseif s[1]=='put' then local f=assert(io.open(app:r(s[2]),'wb'));f:write(s[3]);f:close()
  elseif s[1]=='adopt' then local b=strip(s[2]);D.adopt(app,app.neuro,b,s[3])
  elseif s[1]=='wall' then wall,boot=s[2],s[3]
  elseif s[1]=='package' then D.START=START
  elseif s[1]=='get' then view=D.copy_get(app)
  elseif s[1]=='give' then view=D.copy_put(app,s[2],s[3])
  elseif s[1]=='step' then D.copy_step(app,app.neuro,s[2])
  elseif s[1]=='view' then view=D.view(app)
  elseif s[1]=='flush' then D.flush(app)
  elseif s[1]=='lab' then
    if s[2] then local f=assert(io.open(app:r(D.LAB),'wb'));f:write('1');f:close() else os.remove(app:r(D.LAB)) end
  elseif s[1]=='unblock' then os.remove(app:p(D.DIR))
  elseif s[1]=='reboot' then os.remove(app:r(D.RAM_COPY));os.remove(app:r(D.SAVED));os.remove(app:r('neuro-save-spawned.json'));app=setmetatable({},App)
  elseif s[1]=='fresh' then app=setmetatable({},App) end
  proc(app)
end
local m=app.neuro
local b=m and m.brain or D.load(app).brain
local st={}
local mk=io.open(app:r('neuro-save-spawned.json'),'rb')
for i,v in ipairs(b and b.student or {}) do st[i]=string.format('%.17g',v) end
io.write(json.encode({pend=m~=nil and m.pend~=nil,queue=(m and #m.q>0) and m.q or json.null,gen=b and b.gen,learned=b and b.learned,
  student=#st>0 and st or json.null,mark=mk~=nil,loaded=b~=nil,view=view}))
