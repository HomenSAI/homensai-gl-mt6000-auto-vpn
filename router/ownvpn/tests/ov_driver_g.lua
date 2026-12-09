-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_g.json (stage G part 1, OpenVPN in the module) on the Lua twin and prints the answers as
-- JSON (test_ov_g.py compares them with the Python reference). usage: lua5.1 ov_driver_g.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local O=require('ov_ovpn')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local rc=json.decode(raw)
local cases=strip(rc)
local out={argv={},auth={},parse={},scen={},stop={},bytes={}}
for i,a in ipairs(cases.argv) do
  local r,e=O.argv(a.spec,a.run_dir)
  out.argv[i]={nul(r),nul(e)}
end
out.boot=O.boot_lines()
for i,c in ipairs(rc.auth) do
  local r,e=O.auth_reply(strip(c.input[1]),strip(c.input[2]))
  out.auth[i]={nul(r),nul(e)}
end
for i,c in ipairs(rc.parse) do
  local ev=O.parse(strip(c.input))
  out.parse[i]={out=ev,code=nul(O.event_code(ev))}
end
for i,sc in ipairs(cases.scen) do
  local st,trail=(type(sc.st)=="table" and sc.st or {}),{}
  for k,step in ipairs(rc.scen[i].steps) do
    local op,host,now,facts=step[1],strip(step[2]),step[3],strip(step[4])
    local res
    if op=='may' then
      local ok,code,at=O.may_try(st,host,now,sc.cfg,facts)
      res={ok,nul(code),nul(at)}
    elseif op=='start' then st=O.started(st,now)
    elseif op=='fail' then st,res=O.auth_failed(st,host,now,sc.cfg,facts)
    elseif op=='ok' then st=O.connected(st,host)
    elseif op=='clear' then st=O.clear_excluded(st)
    else st,res=O.stop_result(host,true,facts.exited,facts.waited,st,now,sc.cfg) end
    trail[k]={st=st,res=nul(res)}
  end
  out.scen[i]=trail
end
for i,c in ipairs(rc.stop) do out.stop[i]=O.stop_steps(strip(c.input)) end
for i,b in ipairs(cases.bytes) do
  local h,trail={},{}
  for k,t in ipairs(b.ticks) do
    local info
    h,info=O.bytes_track(h,t[1],O.parse(t[2]))
    trail[k]={h=h,info=info}
  end
  out.bytes[i]=trail
end
out.sess={}
for i,c in ipairs(rc.sess) do
  local s,trail=O.session(c.host,c.port),{}
  for k,line in ipairs(c.steps) do
    local acts,verdict
    if line=='!stop' then s,acts,verdict=O.stopping(s),{},nil
    else s,acts,verdict=O.session_step(s,O.parse(line),k-1) end
    trail[k]={s=s,acts=acts,verdict=nul(verdict)}
  end
  out.sess[i]=trail
end
io.write(json.encode(out))
