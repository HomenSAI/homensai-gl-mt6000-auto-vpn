-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-137 stage 5 «интернет всегда»: the Lua side of test_ov_online137.py. One JSON case on stdin -> one JSON line on stdout.
--   pure  {ops}                 -> the result of every ov_online call (the readiness map, step by step)
--   fresh {cases}               -> ov_ctl._fresh_answer(probes, m) per case
--   app   {conf, ram, steps}    -> the ROUTER's App:judge_tick + App:online_tick per step ({probes, started, jobs, map})
--   replay {file}               -> the controller decisions of test_ov_online137_inv replayed ({n, bad, first})
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_online137.lua <dir of the module's lua files>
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
local raw=json.decode(io.read('*a'))
local OL=require('ov_online')
local function nn(v) if v==nil then return json.null end return v end

if raw.op=='pure' then
  local m=OL.new()
  local c=OL.cfg({})
  local out={}
  for _,op in ipairs(raw.ops) do
    local f=op[1]
    local a={}
    for i=2,#op do a[i-1]=op[i] end
    for i=1,#op-1 do if a[i]==json.null then a[i]=nil end end
    local r
    if f=='due' then r=OL.due(m,a[1],a[2],a[3],a[4],c)
    elseif f=='started' then OL.started(m,a[1],a[2],a[3],a[4],a[5],a[6]);r=nil
    elseif f=='note' then r=OL.note(m,a[1],a[2],a[3],a[4],a[5],strip(a[6]),a[7],a[8])
    elseif f=='light_site' then r=OL.light_site(m,a[1])
    elseif f=='fresh' then r=OL.fresh(m,a[1],a[2],a[3],c)
    elseif f=='dead' then r=OL.dead(m,a[1],a[2])
    elseif f=='stamp' then r=OL.stamp(strip(a[1]),m,strip(a[2]),a[3],c)
    elseif f=='sweep_pick' then r=OL.sweep_pick(m,strip(a[1]),a[2],c)
    elseif f=='view' then r=OL.view(m,a[1],c)
    elseif f=='prune' then OL.prune(m,strip(a[1]));r=nil
    elseif f=='wan_down' then OL.wan_down(m);r=nil
    elseif f=='cfg' then r=OL.cfg(strip(a[1])) end
    out[#out+1]=nn(r)
  end
  io.write(json.encode(out),'\n')
elseif raw.op=='fresh' then
  local Ctl=require('ov_ctl')
  local out={}
  for i,cs in ipairs(raw.cases) do out[i]=Ctl._fresh_answer(strip(cs[1]),cs[2]) end
  io.write(json.encode(out),'\n')
elseif raw.op=='replay' then  -- test_ov_online137_inv: every controller decision of the enumeration, the same do / tunnel / code
  -- CI a13137-b96014e0: one call per line (JSON lines), decoded one at a time - the whole 275 MB file decoded at once was killed (rc -9,
  -- out of memory) in a loaded CI slot
  local f=io.open(raw.file)
  local n,bad,first,i=0,0,{},0
  for line in f:lines() do
    i=i+1
    local c=json.decode(line)
    local mod,name=string.match(c[1],'^(.-)%.(.*)$')
    local M=require(mod)
    local a=strip(c[2])
    local act=M[name](a[1],a[2],a[3],a[4],a[5],a[6],a[7],a[8],a[9]) or {}  -- a13-137 F3: decide_lane_reserve may give nil
    n=n+1
    local got={act['do'],act.tunnel,act.code}
    for k=1,3 do
      local want=c[3][k]
      if want==json.null then want=nil end
      if got[k]~=want then
        bad=bad+1
        if #first<5 then first[#first+1]={i,c[1],tostring(got[1])..'/'..tostring(got[2])..'/'..tostring(got[3]),
          tostring(c[3][1])..'/'..tostring(c[3][2])..'/'..tostring(c[3][3])} end
        break
      end
    end
  end
  f:close()
  io.write(json.encode({n=n,bad=bad,first=#first>0 and first or {}}),'\n')
elseif raw.op=='snapshot139' then
  local c=strip(raw)
  local A=dofile(dir..'/ov_main.lua').App
  local a={settings={},omap=c.omap,ovacct={test={['until']=1050}}}
  a.model=function() return c.model end
  a.ovacct_key=function() return 'test' end
  a.status_table=function() return c.inp.st end
  a.state_inputs=function() return c.inp end
  local out=A.state_build(a,'daemon')
  print(json.encode({out.pair.carrier.state,out.detail.ovpn.v1.auth_wait_s,out.ready.items[1].fresh}))
elseif raw.op=='app' then
  local case=strip(raw)
  local A=dofile(dir..'/ov_main.lua')
  local started={}
  local a=A.new(case.conf,case.ram,function() end)
  a.say=function() end
  a.ctx.run=function(_,argv,stdin) started[#started+1]=stdin;return 0,'','' end
  local out={}
  for _,st in ipairs(case.steps) do
    started={}
    for _,w in ipairs(st.write or {}) do
      local job=(a.ojob or {})[w.tid]
      if job then local f=io.open(job.path,'w');f:write(w.text);f:close() end
    end
    local carriers={}
    for _,c in ipairs(st.carriers) do carriers[c]=true end
    local items={}
    for _,it in ipairs(st.items) do items[#items+1]={it[1],it[2],1,{'1.1.1.1'}} end
    local kp={}
    for tid,x in pairs(st.kp) do kp[tid]={pub=x[1],rx=x[2],idn=x[3]} end
    local probes=a:judge_tick(st.probes,items,{tunnels={}},kp,st.now,st.wan_down==true,carriers,{})
    local res=a:online_tick(probes,items,kp,st.now,st.wan_down==true,carriers,st.ovdevs or {},st.model,st.st)
    local pr={}
    for tid,p in pairs(res) do pr[tid]={p.ok==true,nn(p.ready),nn(p.judged)} end
    local jobs={}
    for tid in pairs(a.ojob or {}) do jobs[#jobs+1]=tid end
    table.sort(jobs)
    local st2,ca={},{}
    for _,s in ipairs(started) do
      local n=0
      for _ in string.gmatch(s,'reply=%$%(dig') do n=n+1 end
      st2[#st2+1]=(string.match(s,'if!(ov[wo]%d)') or '?')..':'..(n==1 and 'L' or 'F')
      if string.find(s,"ip='[0-9]") then ca[#ca+1]=(string.match(s,'if!(ov[wo]%d)') or '?') end  -- a13-142 F1: a recent address offered
    end
    local view=OL.view(a.omap,st.now,OL.cfg(a.settings))
    local mp={}
    for _,x in ipairs(view.items) do mp[#mp+1]={x.key,x.state,nn(x.why),nn(x.kind)} end
    out[#out+1]={probes=pr,started=#st2>0 and st2 or json.null,jobs=#jobs>0 and jobs or json.null,map=#mp>0 and mp or json.null,cached=#ca>0 and ca or json.null}
  end
  io.write(json.encode(out),'\n')
end
