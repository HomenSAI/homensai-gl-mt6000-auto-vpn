-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-119 reserve start server: the Lua side of test_ov_reserverank119.py. One JSON case on stdin -> one JSON result on stdout.
--   best    {wg, active, rank}  -> ov_prov.best_start
--   attach  {model, rank}       -> the pair's reserve tunnel {id, active, identity} after ov_prov.attach_reserve
-- usage: lua5.1 ov_driver_rank119.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local PV=require('ov_prov')
if case.op=='best' then
  print(json.encode({PV.best_start(case.wg,case.active,case.rank)}))
elseif case.op=='attach' then
  local m=PV.attach_reserve(case.model,0,nil,case.rank)
  local out=json.null
  for _,c in ipairs(m.channels) do
    if c.role=='pair' and type(c.reserve)=='table' then
      for _,t in ipairs(m.tunnels) do
        if t.id==c.reserve.primary then out={id=t.id,active=t.active,identity=t.identity} end
      end
    end
  end
  print(json.encode(out))
end
