-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- trio 07.12: the Lua twin of test_ov_judge130.J7 - the ROUTER's App:judge_tick / judge_start / judge_collect run step by step (Codex: the
-- Lua daemon side was never executed). stdin {conf, ram, steps}; stdout one JSON line [{probes, said, started, jobs} per step]
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_judge130app.lua <dir of the module's lua files>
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
local said,started={},{}
local fail_log
local a=A.new(case.conf,case.ram,function(line)
  if fail_log then error('injected log sink failure') end
  said[#said+1]=line
end)
a.ctx.run=function(_,argv,stdin) started[#started+1]=stdin;return 0,'','' end
local items={{'t1','ovw1',1,{'1.1.1.1'}},{'t2','ovw2',1,{'1.1.1.1'}},{'t3','ovw3',1,{'1.1.1.1'}}}
local out={}
for _,st in ipairs(case.steps) do
  said,started={},{}
  fail_log=st.fail_log
  if st.write~=nil then
    local job=(a.jjob or {})[st.write.tid]
    if job then local f=io.open(job.path,'w');f:write(st.write.text);f:close() end
  end
  local carriers,pair_reserves={},{}
  for _,c in ipairs(st.carriers) do carriers[c]=true end
  for _,tid in ipairs(st.pair_reserves or {}) do pair_reserves[tid]=true end
  local kp={t1={pub='P1',rx=st.rx[1]},t2={pub='P2',rx=st.rx[2]}}
  local info={tunnels={t1={hs_age=30},t2={hs_age=30}}}
  local res=a:judge_tick(st.probes,items,info,kp,st.now,st.wan_down==true,carriers,pair_reserves)
  local pr={}
  for tid,p in pairs(res) do
    pr[tid]={p.ok==true,p.passive==true,p.nocap==true,p.wait_sites==true,p.judged or json.null}
  end
  local jobs={}
  for tid in pairs(a.jjob or {}) do jobs[#jobs+1]=tid end
  table.sort(jobs)
  local st2={}
  for _,s in ipairs(started) do st2[#st2+1]=string.match(s,"if!(ovw%d)") or '?' end
  out[#out+1]={probes=pr,said=#said>0 and said or json.null,started=#st2>0 and st2 or json.null,jobs=#jobs>0 and jobs or json.null}
end
io.write(json.encode(out),'\n')
