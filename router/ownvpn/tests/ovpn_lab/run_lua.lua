-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Stage G part 3 lab helper: the Lua OpenVPN executor (lua/ov_ovrun.lua, RealIO) against the lab servers:
-- connect(0) -> switch (make-before-break to host 2) -> check -> down. Prints the results as JSON.
-- usage: lua5.1 run_lua.lua <router/ownvpn> <job.json>   job = {entry, secret, table, run, target}
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local R=require('ov_ovrun')
local f=assert(io.open(arg[2],'rb'));local job=json.decode(f:read('*a'));f:close()
local function strip(v)  -- cjson null -> nil (the modules see absent values like Python's None)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={};for k,x in pairs(v) do o[k]=strip(x) end;return o
end
job=strip(job)
local function tbl()
  local p=io.popen('ip route show table '..tonumber(job.table))
  local s=p:read('*a');p:close()
  return s
end
local t=R.Tunnel(job.entry,job.table,job.secret,job.run,job.target)
local out={socket=R.SOCKET}
local t0=R.now()
out.connect=t:connect(0);out.connect_s=R.now()-t0;out.table1=tbl()
t0=R.now()
out.switch=t:switch();out.switch_s=R.now()-t0;out.table2=tbl()
local v,c=t:check();out.check={v,c or json.null}
local procs={}
for d in pairs(t.procs) do procs[#procs+1]=d end
out.procs_before_down=procs
t:down()
local left=0
for _ in pairs(t.procs) do left=left+1 end
out.procs_after_down=left;out.table3=tbl()
io.write(json.encode(out))
