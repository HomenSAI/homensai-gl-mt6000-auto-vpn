-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-103 flash: the Lua side of test_ov_flash103.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit      {cases}: ov_tlog shared steps (see py unit_py) -> [[answer, journal] ...] per case
--   crash     {path, old, new, at='rename'|'write'}: the old file written, then the durable write of the new one is KILLED (os.exit 9)
--             right before its rename / during its write - the process never answers (the test reads the files)
--   write     {path, data, sync}: E.write_bytes -> {sync: the `sync` / directory-sync calls made}
--   sweep     {dir, age}: E.pending_sweep -> names
--   boot_app  {conf, ram, boot, now, wall, synced}: App:cmd_boot with the return / the owner checks stubbed -> {lines, restore}
--   app       {conf, ram, boot, now, wall, synced, steps}: App:tlog_begin / tlog_end / tlog_switch / status merge -> {answers, writes, lines}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_flash103.lua <dir of the module's lua files>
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
local function nul(v) if v==nil then return json.null end;return v end
local E=require('ov_exec')
local TL=require('ov_tlog')

if case.op=='unit' then
  local out={}
  for _,c in ipairs(case.cases) do
    local lg=TL.clean(c.lg or TL.new())
    local ans={}
    for _,s in ipairs(c.steps) do
      local r
      if s.op=='clean' then lg=TL.clean(s.x);r=true
      elseif s.op=='begin' then r=TL.begin(lg,s.key,s.kind,s.boot,s.up,s.wall,s.ids)
      elseif s.op=='finish' then r=nul(TL.finish(lg,s.key,s.code,s.up,s.wall,s.ids,s.boot))
      elseif s.op=='drop' then r=TL.drop(lg,s.key)
      elseif s.op=='stale' then r=TL.stale(lg,s.boot)
      elseif s.op=='switch' then r=TL.switch(lg,s.before,s.after,s.recs,s.boot,s.up,s.wall,s.code,s.may)
      elseif s.op=='interrupted' then r=TL.interrupted(lg,s.boot,s.action,s.code)
      elseif s.op=='capped' then r=TL.capped(s.writes,s.now,s.kind)
      elseif s.op=='view' then r=TL.view(lg,s.boot,s.n)
      elseif s.op=='merge' then r=TL.merge(s.rows,lg,s.boot)
      end
      ans[#ans+1]={r,json.decode(json.encode(lg))}
    end
    out[#out+1]=ans
  end
  print(json.encode(out))
  return
end

if case.op=='crash' then
  E.write_json(case.path,case.old,true)
  if case.at=='rename' then
    os.rename=function() os.exit(9) end
  else
    io.open=(function(orig) return function(p,m)
      local f=orig(p,m)
      if m=='wb' and string.find(p,'.pending',1,true) then
        f:write(string.sub(json.encode(case.new),1,5));f:flush();os.exit(9)
      end
      return f
    end end)(io.open)
  end
  E.write_json(case.path,case.new,true)
  print(json.encode({survived=true}))
  return
end

if case.op=='write' then
  local n=0
  local ex=os.execute
  os.execute=function(c) if c=='sync' then n=n+1 end;return ex(c) end
  E.write_bytes(case.path,case.data,case.sync)
  os.execute=ex
  print(json.encode({sync=n}))
  return
end

if case.op=='sweep' then
  print(json.encode(E.pending_sweep(case.dir,nil,case.age)))
  return
end

local A=dofile(dir..'/ov_main.lua')
local function app(lines)
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  a.ctx.clock=function() return case.now end
  a.ctx.wall=function() return case.wall end
  a.ctx.boot_id=function() return case.boot end
  a.clock_synced=function() return case.synced==true end
  return a
end

if case.op=='boot_app' then
  local lines,rest={},{}
  local a=app(lines)
  a.restore=function(_,reason) rest[#rest+1]=reason;return 'R' end
  a.unknown_mode=function(_,by) rest[#rest+1]='unknown-'..by;return 'U' end
  a.mode_allowed=function() return {ok=false,bad=false,code=require('ov_codes').code('OWN-OFF')} end
  a:cmd_boot()
  print(json.encode({lines=lines,restore=rest}))
  return
end

if case.op=='app' then
  local lines={}
  local a=app(lines)
  local writes=0
  local wj=E.write_json
  E.write_json=function(p,o,s) if string.sub(p,-#TL.FILE)==TL.FILE then writes=writes+1 end;return wj(p,o,s) end
  local ans={}
  for _,s in ipairs(case.steps) do
    if s.now then case.now=s.now end
    if s.boot then case.boot=s.boot end
    local r
    if s.op=='begin' then r=a:tlog_begin(s.key,s.kind,s.ids)
    elseif s.op=='end' then local x=a:tlog_end(s.key,s.code,s.ids);r=x~=nil
    elseif s.op=='boot' then r=#a:tlog_boot(s.action)
    elseif s.op=='switch' then
      a.trans={open=s.after or {}}
      if s.fresh~=nil then a.tlog_fresh=s.fresh end
      r=a:tlog_switch(s.before or {},s.recs or {})
    elseif s.op=='rows' then
      r=TL.merge({kinds={},recent={},total=0},a:tlog_read(),case.boot)
    end
    ans[#ans+1]=nul(r)
  end
  E.write_json=wj
  print(json.encode({answers=ans,writes=writes,lines=lines,log=json.decode(json.encode(a:tlog_read()))}))
  return
end
