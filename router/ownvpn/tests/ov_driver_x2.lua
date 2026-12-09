-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, 23.11 (2): the Lua side of the wiring tests of test_ov_x.py / test_ov_x2.py: the owner's hold of a channel member
-- (App:manual_holds / App:set_manual) and the page settings (RPC ownvpn set:/lane:, the status settings / warm freshness),
-- on a temporary directory. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_x2.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local app=A.new(case.conf,case.ram,function() end)
app.root=''
if case.clock then app.ctx.clock=function() return case.clock end end
local models=strip(case.models)
local out={}
for i,s in ipairs(case.steps) do
  local r={}
  if s.op=='rpc' then
    local res=strip(json.decode(app:rpc('ownvpn',json.encode({action=s.action,version=s.version}))))
    local stt=res.status or res
    r.code=res.code;r.done=res.done;r.settings=stt.settings;r.warm=stt.warm
    local lo={}
    for _,l in ipairs(type(stt.lanes)=='table' and stt.lanes or {}) do lo[l.set]=l.other_protocol end
    r.lanes=lo
    r.saved=E.read_json(app:p('settings.json'))
  else
    local m=models[s.model]
    if s.op=='set' then app:set_manual(m,s.cid,s.tid) else r.holds=app:manual_holds(m) end
    r.file=E.read_json(app:p('manual.json'))
  end
  out[i]=r
end
print(json.encode(out))
