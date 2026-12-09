-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 shadow: the SCIENCE SHADOW of the failure detector (pure, read only). Python twin: py/ov_shadow.py (the
-- reference: read its header - the methods, hit / false alarm / miss, the lead, the store, the comparison run). Shared cases:
-- tests/test_ov_shadow111.py + tests/ov_driver_shadow111.lua.
--   M.new() M.mstep(m,ms,ok,rtt,txnorx,need) M.step(sh,now,probes,dead,need,reset) M.add(store,wall,evs,nv,days) M.observe(store,wall,days)
--   M.summary(store,wall,hours) M.run_start(store,wall,secs,by) M.run_stop(store,wall,why) M.run_due(store,wall) M.run_fields(run)
--   M.clean(store) M.view(store,wall,on,days,cost,paused) M.cost_add(cost,us) M.days(v) M.run_secs(v)
local M={}
M.METHODS={'prod','kofn','ewma','cusum_loss','cusum_rtt'}
M.MATCH=60
M.HOLD_MAX=600
M.TUNNELS=16
M.EVENTS=200
M.SHOW=50
M.K=3;M.N=5
M.EW_A=4;M.EW_ON=600;M.EW_OFF=300
M.CL_LOST=3912;M.CL_KEPT=-681;M.CL_H=8000
M.CR_WARM=10;M.CR_HOLD=300
M.DAYS={1,30,7}
M.RUN={600,86400,3600}
M.BUDGET_US=30000
M.PAUSE=3600
M.FILE='shadow.json'
M.FLASH_EVERY=3600
local KIND3={hit=true,fa=true,miss=true}
local MSET={}
for _,m in ipairs(M.METHODS) do MSET[m]=true end
local floor=math.floor
local function isnum(v) return type(v)=='number' and v==v end
local function isint(v) return type(v)=='number' and v==floor(v) end
local function keys(t) local o={};for k in pairs(t or {}) do o[#o+1]=k end;table.sort(o);return o end
local function idiv(a,b) return floor(a/b) end
local function count1(q) local n=0;for i=1,#q do if string.sub(q,i,i)=='1' then n=n+1 end end;return n end

function M.ds(x) return floor(x*10+0.5) end
function M.days(v) local lo,hi,de=M.DAYS[1],M.DAYS[2],M.DAYS[3];if isint(v) and v>=lo and v<=hi then return v end;return de end
function M.run_secs(v) local lo,hi,de=M.RUN[1],M.RUN[2],M.RUN[3];if isint(v) and v>=lo and v<=hi then return v end;return de end
function M.new() return {t={}} end

local function fresh(m)
  if m=='prod' then return {a=0,f=0} end
  if m=='kofn' then return {a=0,q=''} end
  if m=='ewma' then return {a=0,e=0} end
  if m=='cusum_loss' then return {a=0,s=0} end
  return {a=0,s=0,b=0,n=0,d=0}
end
local function reset(ms,m)
  local x=fresh(m)
  x.r=ms.r;x.p=ms.p
  return x
end

function M.mstep(m,ms,ok,rtt,txnorx,need)
  if m=='prod' then
    if ok then ms.f=0 else ms.f=ms.f+1 end
    if txnorx and not ok then ms.f=math.max(ms.f,need) end
    ms.a=(ms.f>=need) and 1 or 0
  elseif m=='kofn' then
    local q=ms.q..(ok and '0' or '1')
    if #q>M.N then q=string.sub(q,#q-M.N+1) end
    ms.q=q
    ms.a=(count1(q)>=M.K) and 1 or 0
  elseif m=='ewma' then
    ms.e=idiv(ms.e*(10-M.EW_A)+(ok and 0 or 1000)*M.EW_A+5,10)
    if ms.e>=M.EW_ON then ms.a=1 elseif ms.e<M.EW_OFF then ms.a=0 end
  elseif m=='cusum_loss' then
    if ok and ms.a==1 then ms.a=0;ms.s=0
    else
      ms.s=math.max(0,ms.s+(ok and M.CL_KEPT or M.CL_LOST))
      if ms.s>=M.CL_H then ms.a=1 end
    end
  elseif ok and rtt~=nil then
    if ms.n<M.CR_WARM then
      if ms.n==0 then ms.b=rtt else ms.b=idiv(ms.b*ms.n+rtt+idiv(ms.n,2),ms.n+1) end
      ms.n=ms.n+1
      return ms
    end
    local b=ms.b
    local k=math.max(20,idiv(b,4))
    local h=math.max(400,3*b)
    if ms.a==0 then
      ms.s=math.min(4*h,math.max(0,ms.s+rtt-b-k))
      if ms.s>=h then ms.a=1;ms.s=0;ms.d=0 end  -- the alarm; the sum starts anew
    elseif rtt<=b+k then ms.a=0  -- an answer at the calm level again: the alarm ends
    else
      ms.d=ms.d+1
      if ms.d>=M.CR_HOLD then ms.a=0;ms.s=0;ms.n=0;ms.b=0;ms.d=0 end  -- the slow level is the new normal: learn again
    end
    if ms.a==0 and ms.n>=M.CR_WARM and rtt<=b+k then ms.b=idiv(15*b+rtt+8,16) end
  end
  return ms
end

local function probe(p)
  if type(p)=='table' then
    local r=p.rtt
    local rtt=nil
    if isnum(r) and r>=0 then rtt=floor(r+0.5) end
    return p.ok==true,rtt,p.txnorx==true
  end
  return p==true,nil,false
end

function M.step(sh,now,probes,dead,need,rst)
  local t={}
  if type(sh)=='table' and type(sh.t)=='table' then for k,v in pairs(sh.t) do if type(k)=='string' and type(v)=='table' then t[k]=v end end end
  sh={t=t}
  probes=type(probes)=='table' and probes or {}
  local dset={}
  for _,d in ipairs(dead or {}) do if type(d)=='string' then dset[d]=true end end
  if not (isint(need) and need>=1) then need=3 end
  local evs,nv={},0
  local n=0
  for _ in pairs(sh.t) do n=n+1 end
  for _,tid in ipairs(keys(probes)) do
    if sh.t[tid]==nil and n<M.TUNNELS then sh.t[tid]={};n=n+1 end
  end
  for _,tid in ipairs(keys(sh.t)) do
    local tm=sh.t[tid]
    local here=probes[tid]~=nil
    local ok,rtt,txnorx=false,nil,false
    if here then ok,rtt,txnorx=probe(probes[tid]) end
    local verdict=here and dset[tid]==true and not rst
    if verdict then nv=nv+1 end
    for _,m in ipairs(M.METHODS) do
      local ms=type(tm[m])=='table' and tm[m] or fresh(m)
      if rst then ms=reset(ms,m)
      elseif here then
        local was=ms.a
        ms=M.mstep(m,ms,ok,rtt,txnorx,need)
        if ms.a==1 and was==0 then
          evs[#evs+1]={tid,m,'alarm',0}
          if ms.p~=nil then evs[#evs+1]={tid,m,'hit',M.ds(ms.p-now)};ms.p=nil
          elseif ms.r==nil then ms.r=now end
        end
        if verdict then
          if ms.r~=nil then evs[#evs+1]={tid,m,'hit',M.ds(now-ms.r)};ms.r=nil
          elseif ms.a==1 and isnum(ms.r0) then evs[#evs+1]={tid,m,'hit',M.ds(math.min(now-ms.r0,M.MATCH))}
          else
            if ms.p~=nil then evs[#evs+1]={tid,m,'miss',0} end  -- an older verdict still waits: a miss now (see py)
            ms.p=now
          end
        end
        if ms.a==1 and was==0 then ms.r0=now elseif ms.a==0 then ms.r0=nil end
      end
      local r,p=ms.r,ms.p
      if r~=nil and ((ms.a==0 and now-r>M.MATCH) or now-r>M.HOLD_MAX) then evs[#evs+1]={tid,m,'fa',0};ms.r=nil end
      if p~=nil and now-p>M.MATCH then evs[#evs+1]={tid,m,'miss',0};ms.p=nil end
      tm[m]=ms
    end
    if not here then
      local idle=true
      for _,m in ipairs(M.METHODS) do if tm[m].r~=nil or tm[m].p~=nil then idle=false end end
      if idle then sh.t[tid]=nil end
    end
  end
  return sh,evs,nv
end

local function bucket(store,h)
  local b=store.b[#store.b]
  if b==nil or b.h~=h then b={h=h,o=1,v=0,m={}};store.b[#store.b+1]=b end
  return b
end
local function acc(mm,m,kind,lead)
  local row=mm[m]
  if type(row)~='table' or #row~=5 then row={0,0,0,0,0};mm[m]=row end
  if kind=='hit' then row[1]=row[1]+1;row[2]=row[2]+lead
  elseif kind=='fa' then row[3]=row[3]+1
  elseif kind=='miss' then row[4]=row[4]+1
  elseif kind=='alarm' then row[5]=row[5]+1 end
end
local function prune(store,h,nd)
  local lo=h-nd*24
  local o={}
  for _,b in ipairs(store.b) do if b.h>lo then o[#o+1]=b end end
  store.b=o
  local e={}
  for _,x in ipairs(store.e) do if x[1]>=(lo+1)*3600 then e[#e+1]=x end end  -- the events follow the retention too (see py)
  store.e=e
end

function M.observe(store,wall,nd)
  local h=floor(wall/3600)
  local last=store.b[#store.b]
  if last~=nil and last.h==h then return false end
  bucket(store,h)
  prune(store,h,M.days(nd))
  return true
end

function M.add(store,wall,evs,nv,nd)
  if #evs==0 and (nv or 0)==0 then return false end
  local h=floor(wall/3600)
  local b=bucket(store,h)
  b.v=b.v+nv
  local run=store.run
  local live=type(run)=='table' and run.t0<=wall and wall<run['end']
  if live then run.v=run.v+nv end
  local w=floor(wall)
  for _,ev in ipairs(evs) do
    acc(b.m,ev[2],ev[3],ev[4])
    if live then acc(run.m,ev[2],ev[3],ev[4]) end
    if ev[3]~='alarm' then store.e[#store.e+1]={w,ev[1],ev[2],ev[3],ev[4]} end
  end
  if #store.e>M.EVENTS then
    local o={}
    for i=#store.e-M.EVENTS+1,#store.e do o[#o+1]=store.e[i] end
    store.e=o
  end
  store.k=store.k+1
  prune(store,h,M.days(nd))
  return true
end

local function mview(rows)
  local out={}
  rows=type(rows)=='table' and rows or {}
  for _,m in ipairs(M.METHODS) do
    local r=rows[m]
    if type(r)~='table' or #r~=5 then r={0,0,0,0,0} end
    local x={det=r[1],fa=r[3],miss=r[4],alarms=r[5]}
    if r[1]>0 then x.lead=floor(r[2]/r[1]+0.5)/10 end
    out[m]=x
  end
  return out
end

function M.summary(store,wall,hours)
  local h=floor(wall/3600)
  local hfrom=h-hours+1
  local rows={}
  for _,m in ipairs(M.METHODS) do rows[m]={0,0,0,0,0} end
  local v,obs=0,0
  for _,b in ipairs(store.b) do
    if b.h>=hfrom then
      if b.o==1 then obs=obs+1 end
      v=v+b.v
      for _,m in ipairs(M.METHODS) do
        local r=b.m[m]
        if type(r)=='table' and #r==5 then for i=1,5 do rows[m][i]=rows[m][i]+r[i] end end
      end
    end
  end
  return {hours=hours,obs=obs,v=v,m=mview(rows)}
end

function M.run_stop(store,wall,why)
  local run=store.run
  if type(run)~='table' then return nil end
  store.run=nil
  run.stop=why
  run.at=floor(wall)
  store.last=run
  return run
end

function M.run_start(store,wall,secs,by)
  if type(store.run)=='table' then M.run_stop(store,wall,'restart') end
  local s=M.run_secs(secs)
  local w=floor(wall)
  if by~='owner' and by~='page' and by~='test' then by='owner' end
  store.run={t0=w,['end']=w+s,secs=s,by=by,v=0,m={}}
  return store.run
end

function M.run_due(store,wall)
  local run=store.run
  if type(run)=='table' and wall>=run['end'] then return M.run_stop(store,wall,'done') end
  return nil
end

function M.run_fields(run)
  local mv=mview(run.m)
  local parts={}
  for _,m in ipairs(M.METHODS) do
    local x=mv[m]
    parts[#parts+1]=string.format('%s %d/%d/%d',m,x.det,x.fa,x.miss)..(x.lead~=nil and string.format(' %+.1fs',x.lead) or '')
  end
  local secs=run.secs
  if isint(run.at) then secs=run.at-run.t0 end
  return {{'seconds',secs},{'verdicts',run.v},{'stop',run.stop},{'methods',table.concat(parts,'; ')}}
end

local function clean_rows(m)
  local out={}
  if type(m)=='table' then
    for _,k in ipairs(M.METHODS) do
      local r=m[k]
      if type(r)=='table' and #r==5 and isint(r[1]) and isint(r[2]) and isint(r[3]) and isint(r[4]) and isint(r[5]) then
        out[k]={r[1],r[2],r[3],r[4],r[5]}
      end
    end
  end
  return out
end
local function clean_run(r)
  if type(r)~='table' or not (isint(r.t0) and isint(r['end']) and isint(r.secs) and isint(r.v)) then return nil end
  local out={t0=r.t0,['end']=r['end'],secs=r.secs,v=r.v,by=type(r.by)=='string' and r.by or 'owner',m=clean_rows(r.m)}
  if isint(r.at) then out.at=r.at end
  if r.stop=='done' or r.stop=='owner' or r.stop=='restart' or r.stop=='off' then out.stop=r.stop end
  return out
end

function M.clean(store)
  local good=type(store)=='table' and type(store.b)=='table'
  local s=type(store)=='table' and store or {}
  local b={}
  for _,x in ipairs(type(s.b)=='table' and s.b or {}) do
    if type(x)=='table' and isint(x.h) and isint(x.v) then b[#b+1]={h=x.h,o=(x.o==1) and 1 or 0,v=x.v,m=clean_rows(x.m)} end
  end
  table.sort(b,function(p,q) return p.h<q.h end)
  local e={}
  for _,x in ipairs(type(s.e)=='table' and s.e or {}) do
    if type(x)=='table' and #x==5 and isint(x[1]) and type(x[2])=='string' and MSET[x[3]] and KIND3[x[4]] and isint(x[5]) then
      e[#e+1]={x[1],x[2],x[3],x[4],x[5]}
    end
  end
  if #e>M.EVENTS then local o={};for i=#e-M.EVENTS+1,#e do o[#o+1]=e[i] end;e=o end
  local out={b=b,e=e,k=(isint(s.k) and s.k>=0) and s.k or 0}
  out.run=clean_run(s.run)
  out.last=clean_run(s.last)
  return out,(good or store==nil)
end

local function rview(run,wall)
  if run==nil then return nil end
  local out={t0=run.t0,['end']=run['end'],secs=run.secs,by=run.by,v=run.v,m=mview(run.m),at=run.at,stop=run.stop}
  if run.at==nil then out.left=math.max(0,run['end']-floor(wall)) end
  return out
end

function M.view(store,wall,on,nd,cost,paused)
  nd=M.days(nd)
  local e={}
  for i=math.max(1,#store.e-M.SHOW+1),#store.e do e[#e+1]=store.e[i] end
  local out={on=on==true,days=nd,methods={'prod','kofn','ewma','cusum_loss','cusum_rtt'},match=M.MATCH,d1=M.summary(store,wall,24),
    dn=M.summary(store,wall,nd*24),e=e,k=store.k,run=rview(store.run,wall),last=rview(store.last,wall)}
  if type(cost)=='table' then out.cost=cost end
  if isnum(paused) then out.paused=floor(paused) end
  return out
end

function M.cost_add(cost,us)
  local c=cost
  if not (type(c)=='table' and isint(c.n) and isint(c.avg) and isint(c.max)) then c={n=0,avg=0,max=0} end
  local u=0
  if isnum(us) and us>=0 then u=floor(us) end
  local avg
  if c.n==0 then avg=u else avg=idiv(7*c.avg+3*u+5,10) end
  local o={n=c.n+1,avg=avg,max=math.max(c.max,u)}
  return o,(o.n>=10 and o.avg>M.BUDGET_US)
end

return M
