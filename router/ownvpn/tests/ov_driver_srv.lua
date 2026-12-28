-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-81 the page «Servers and lines»: the Lua side of test_ov_srv.py.
--   lua5.1 ov_driver_srv.lua <lua dir>   stdin: [{fn="module.function",args=[...],raw=bool}] -> [[returned values...]]
--   raw = the arguments keep json.null (the request of the page), else a null is absent like everywhere in the module
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function pack(...)
  local n=select('#',...)
  local o={}
  for i=1,n do local v=select(i,...);if v==nil then v=json.null end;o[i]=v end
  return o
end
if arg[2]=='ping' then  -- OV_MAIN_LIB=1: one App:ping_note step {ram,model,probes,pending,now}
  local c=strip(json.decode(io.read('*a')))
  local a=dofile(arg[1]..'/ov_main.lua').new(c.ram,c.ram,function() end)
  a:ping_note(c.model,c.probes,{pending=c.pending},c.now)
  return
end
if arg[2]=='lsnd' then  -- OV_MAIN_LIB=1: App.upload_ls_ok of every text on stdin ([text...] -> [bool...])
  local App=dofile(arg[1]..'/ov_main.lua').App
  local o={}
  for i,t in ipairs(json.decode(io.read('*a'))) do o[i]=App.upload_ls_ok(t) end
  print(json.encode(o))
  return
end
if arg[2]=='killswitch' then  -- OV_MAIN_LIB=1, review 26.11: the routing kill switch of cmd_early / cmd_boot / cmd_tick (repair) {conf,ram,model,cmd}
  local c=strip(json.decode(io.read('*a')))
  local a=dofile(arg[1]..'/ov_main.lua').new(c.conf,c.ram,function() end)
  local seen={}
  a.ctx.run=function(_,argv) seen[#seen+1]=table.concat(argv,' ');return 0,'','' end
  a.mode=function() return 'on' end
  a.mode_allowed=function() return {ok=true,bad=false} end
  a.model=function() return c.model end
  a.want=function() return {} end
  a.gate=function() return {ok=true,reasons={},unread={}} end
  a.boot_notes=function() end
  a.own_sync=function() return true end
  a.own_purge=function(_,m) return m end
  a.tick_gate=function() return nil end
  if c.cmd=='cmd_tick' then
    a.kernel=function() return {observed={nft_present=false,links={}}} end
    a.converge=function() error('STOP') end
  else
    a.kernel=function() error('STOP') end
  end
  local ok,err=pcall(a[c.cmd],a)
  if ok or not string.find(tostring(err),'STOP',1,true) then error('not stopped at the kill switch: '..tostring(err)) end
  print(json.encode(seen))
  return
end
local calls=json.decode(io.read('*a'))
local out={}
for i,c in ipairs(calls) do
  local n=#c.args
  local m,f=string.match(c.fn,'^([%w_]+)%.([%w_]+)$')
  local args=c.raw and c.args or strip(c.args)
  for k=1,n do  -- what JSON cannot carry: bytes ({__hex__=...}), a resolver function ({__map__={name=ip}})
    local v=args[k]
    if type(v)=='table' then
      local function unhex(x)
        if type(x)~='table' then return x end
        if type(x.__hex__)=='string' then return (string.gsub(x.__hex__,'%x%x',function(h) return string.char(tonumber(h,16)) end)) end
        if type(x.__map__)=='table' then local m=x.__map__;return function(h) return m[h] end end
        local o={}
        for i2,y in pairs(x) do o[i2]=unhex(y) end
        return o
      end
      args[k]=unhex(v)
    end
  end
  out[i]=pack(require(m)[f](unpack(args,1,n)))
end
print(json.encode(out))
