-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, golden rule part two: the Lua side of the App wiring tests of test_ov_w.py (the background check of the
-- spare servers: App:warm_step with a fake command runner). One JSON case on stdin -> one JSON result on stdout (the shape of
-- run_py there).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_w2.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local Ctl=require('ov_ctl')
local A=dofile(dir..'/ov_main.lua')
require('ov_neurod').START=nil  -- the counts of the test are its own checks

local model=strip(case.model)
local calls,said={},{}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') end)
app.root=''
app.ctx.secrets=strip(case.secrets) or {}
local hs=0
app.ctx.run=function(_,argv)
  calls[#calls+1]=table.concat(argv,' ')
  if argv[1]=='wg' and argv[2]=='show' then
    local srv
    for _,s in ipairs(model.servers) do if s.id==case.pubof then srv=s end end
    return 0,(srv and srv.pub or '')..'\t'..tostring(hs)..'\n',''
  end
  return 0,'',''
end
for k,v in pairs(strip(case.settings) or {}) do app.settings[k]=v end
local cfg=app:ctl_cfg()
local st=strip(case.state) or {}
local out={steps={}}
for i,s in ipairs(case.steps) do
  hs=s.hs or 0
  if s.clock then app.ctx.clock=function() return s.clock end end
  calls={};said={}
  local act={['do']=s.act or 'none'}
  local ok,res=pcall(app.warm_step,app,model,st,act,nn(s.wan),strip(s.facts) or {},s.now,cfg)
  if ok then st=res end
  local w=st.warm
  out.steps[i]={ok=ok,cmds=calls,said=said,warm=w or NULL,rank=st.rank,flying=app.warm~=nil}
end
if case.neuro then  -- a13-158: what the net got from the real hooks
  local rows={}
  for i,l in ipairs(app.neuro and app.neuro.q or {}) do local r=json.decode(l);rows[i]={sid=r.sid,y=r.y,n=r.n} end
  out.neuro={rows=rows,learned=app.neuro and app.neuro.brain.learned or 0,pend=app.neuro~=nil and app.neuro.pend~=nil}
end
print(json.encode(out))
