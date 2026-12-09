-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Security review of -111: the Lua side of test_ov_sec111.py. One JSON case on stdin -> one JSON answer on stdout.
--   gate      {conf, ram, pin, ready, go, wait}: wait for the go file, then ONE ov_stick.pin_gate (M-1: run by many processes at once)
--   inbox     {config, now, ask, inp, st, q, up, pin, body}: telegram.ownvpn_inbox on the given files (L-1 / L-2 / L-3)
--   bind      {item, mid, path, ask}: telegram.ownvpn_ask_bind (L-1)
--   recover   {conf}: App.store_recover (L-6: the removal journal)
--   sweep     {dir}: ov_exec.rpc_in_sweep (L-4)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_sec111.lua <module lua dir> <homensai-vpn lua dir>
local dir,vdir=arg[1],arg[2]
package.path=dir..'/?.lua;'..vdir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local function nul(v) if v==nil then return json.null end;return v end
local function exists(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
local function readf(p) local f=io.open(p,'rb');if not f then return nil end;local s=f:read('*a');f:close();return s end
local out

if case.op=='gate' then
  local A=dofile(dir..'/ov_main.lua')
  local SK=require('ov_stick')
  if case.wait then SK.PIN_WAIT=case.wait end
  local app=A.new(case.conf,case.ram,function() end)
  if case.ready then local f=io.open(case.ready,'wb');f:write('1');f:close() end
  if case.go then while not exists(case.go) do os.execute('sleep 0.01') end end
  out={code=nul(SK.pin_gate(app,case.pin,'page'))}
elseif case.op=='recover' then
  local A=dofile(dir..'/ov_main.lua')
  out={r=A.App.store_recover(case.conf)}
elseif case.op=='rpcsweep' then  -- an ownvpn call with a stale request file: the answer is the only stdout line
  local A=dofile(dir..'/ov_main.lua')
  A.App.RPC_DIR=case.dir
  local app=A.new(case.conf,case.ram)
  local res=app:rpc('ownvpn',case.text)
  io.write('ANSWER ',res,'\n')
  return
elseif case.op=='sweep' then
  local E=require('ov_exec')
  out={n=E.rpc_in_sweep(case.dir)}
elseif case.op=='inbox' or case.op=='bind' then
  local T=require('telegram')
  local canon=require('canon')
  local d={}
  d.read=function(p) return readf(p) end
  d.write_private=function(p,t) local f=assert(io.open(p,'wb'));f:write(t);f:close() end
  if case.op=='bind' then
    out={r=T.ownvpn_ask_bind(d,case.item,case.mid,case.path,case.ask)}
  else
    local calls={}
    local call=function(_,m,p)
      calls[#calls+1]={m,json.decode(p)}
      if m=='getUpdates' then return canon.decode(case.body) end
      return {ok=true}
    end
    local up=case.up
    if up==nil then up=false end  -- false = the uptime unknown (see telegram.ownvpn_inbox)
    out={r=nul(T.ownvpn_inbox(d,case.config,case.now,call,case.ask,case.inp,case.st,case.q,up,case.pin)),calls=calls}
  end
end
print(json.encode(out))
