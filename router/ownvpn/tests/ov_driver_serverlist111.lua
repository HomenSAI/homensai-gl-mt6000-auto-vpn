-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 serverlist e2e: the Lua side of test_ov_serverlist_e2e111.py for the power-cut and boot steps (the other steps: the nordpool
-- driver ov_driver_nordpool111.lua). One JSON case on stdin -> one JSON answer on stdout. Tests only.
--   cut  {conf, ram, root, now, resp {kind: [rc, text]}, files {name: json}}: the App with a fake ctx.run; os.rename onto model.json
--        RAISES (the power goes in the middle of the durable write: the temporary file is complete, the rename never happens) and
--        ov_autopool.run(app, true) runs -> {ok, err, said}
--   boot {conf, ram}: a NEW App on the flash directory (a new RAM: the boot) -> {model, sweep (names removed), said}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_serverlist111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local AP=require('ov_autopool')
local said={}
local out
local function kind(argv)
  if argv[1]~='curl' then return 'other' end
  local u=argv[#argv]
  local n=string.match(u,'dns%.google/resolve%?name=([^&]+)')
  if n then return 'doh:'..n end
  if string.find(u,'/countries$') then return 'countries' end
  local tech=string.match(u,'identifier%]=([a-z_]+)') or '?'
  local c=string.match(u,'filters%[country_city_id%]=(%d+)')
  if c then return 'city:'..c..':'..tech end
  c=string.match(u,'filters%[country_id%]=(%d+)')
  if c then return 'country:'..c..':'..tech end
  return 'curl?'
end
if case.op=='cut' then
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  app.root=case.root
  local now=case.now
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return 1800000000 end
  local resp=type(case.resp)=='table' and case.resp or {}
  app.ctx.run=function(_,argv)
    local r=resp[kind(argv)]
    if type(r)~='table' then return 1,'','' end
    return r[1],r[2],''
  end
  local f=io.open(case.ram..'/egress.json','wb')
  f:write(json.encode({v=1,up=now,devs={{dev='ovo1',tunnel='v1',role='pair',ok=now}}}));f:close()
  for name,v in pairs(type(case.files)=='table' and case.files or {}) do
    local g=io.open(case.ram..'/'..name,'wb');g:write(json.encode(v));g:close()
  end
  local rename=os.rename
  os.rename=function(a,b)
    if type(b)=='string' and string.match(b,'/model%.json$') then error('power cut',0) end
    return rename(a,b)
  end
  local ok,err=pcall(AP.run,app,true)
  os.rename=rename
  out={ok=ok,err=tostring(err),said=said}
elseif case.op=='boot' then
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  local m=app:model()
  local names=app:flash_sweep()
  out={model=m or json.null,sweep=names,said=said}
else
  error('op '..tostring(case.op))
end
print(json.encode(out))
