-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-110 (owner 30.11 ~16:30, the continuous test while every member is dead): the Lua side of the App wiring tests of
-- test_ov_bridgeend110.py (App:test_step with a fake command runner). One JSON case on stdin -> one JSON result on stdout (the shape of
-- run_py there).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_test110.lua <dir of the module's lua files>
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
local A=dofile(dir..'/ov_main.lua')

local model=strip(case.model)
local calls,said={},{}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+.*)$') end)
app.root=''
app.ctx.secrets=strip(case.secrets) or {}
local hs={}
app.ctx.run=function(_,argv)
  calls[#calls+1]=table.concat(argv,' ')
  if argv[1]=='wg' and argv[2]=='show' then
    local out={}
    for _,s in ipairs(model.servers) do out[#out+1]=s.pub..'\t'..tostring(hs[s.id] or 0) end
    return 0,table.concat(out,'\n')..'\n',''
  end
  return 0,'',''
end
for k,v in pairs(strip(case.settings) or {}) do app.settings[k]=v end
local cfg=app:ctl_cfg()
local st=strip(case.st) or {}
local out={steps={}}
for i,s in ipairs(case.steps) do
  hs=strip(s.hs) or {}
  calls={};said={}
  local act={['do']=s.act or 'none',tunnel=nn(s.tunnel),server=nn(s.server)}  -- a12-112 outage: + the step's server
  local ok,res=pcall(app.test_step,app,model,st,act,nn(s.wan),strip(s.facts) or {},s.now,cfg)
  if ok then st=res else io.stderr:write(tostring(res)..'\n') end
  out.steps[i]={ok=ok,cmds=calls,said=said,warm=(st.warm or {}).ok or NULL,flying=app.test~=nil and app.test.batch~=nil,
    testing=app.test~=nil}
end
print(json.encode(out))
