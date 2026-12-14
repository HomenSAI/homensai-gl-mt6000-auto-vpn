-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-137 C8/C9: the Lua twin of test_ov_switch137.Judge - the ROUTER's App:judge_tick run step by step with the kernel peer records
-- of each step. stdin {conf, ram, steps: [{now, kp, probes, carriers, wan_down, write}], idn: [[t, s, st]], held: [{fx, e, now, fresh}]}
-- stdout one JSON line {rows: [{probes, jobs} per step], idn: [App.judge_idn(...)], keys: [App.judge_key_of(...)]}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_switch137app.lua <dir of the module's lua files>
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
local A=dofile(dir..'/ov_main.lua')
local a=A.new(case.conf,case.ram,function() end)
a.ctx.run=function() return 0,'','' end
a.say=function() return nil end
local items={{'t1','ovw1',1,{'1.1.1.1'}}}
local rows={}
for _,st in ipairs(case.steps or {}) do
  if st.write~=nil then
    local job=(a.jjob or {})[st.write.tid]
    if job then local f=io.open(job.path,'w');f:write(st.write.text);f:close() end
  end
  local carriers={}
  for _,c in ipairs(st.carriers or {}) do carriers[c]=true end
  local res=a:judge_tick(st.probes,items,{tunnels={t1={hs_age=30}}},st.kp,st.now,st.wan_down==true,carriers,{})
  local pr={}
  for tid,p in pairs(res) do pr[tid]={p.ok==true,p.passive==true,p.wait_sites==true,p.judged or json.null} end
  local jobs={}
  for tid in pairs(a.jjob or {}) do jobs[#jobs+1]=tid end
  table.sort(jobs)
  rows[#rows+1]={probes=pr,jobs=#jobs>0 and jobs or json.null}
end
local idn={}
for i,x in ipairs(case.idn or {}) do idn[i]=A.App.judge_idn(x[1],x[2],x[3]) end
local keys={}
for i,x in ipairs(case.keys or {}) do keys[i]=A.App.judge_key_of(x[1]) or json.null end
local held={}  -- a13-137 C10: App:ovpn_held of each case {fx, e, now, fresh}
for i,x in ipairs(case.held or {}) do
  a.ovprobe_seen=x.fx
  a.settings.ovpn_probe_fresh=x.fresh
  local v=a:ovpn_held('v2',x.e,x.now)
  if v==nil then held[i]=json.null else held[i]=v end
end
io.write(json.encode({rows=rows,idn=idn,keys=keys,held=held}),'\n')
