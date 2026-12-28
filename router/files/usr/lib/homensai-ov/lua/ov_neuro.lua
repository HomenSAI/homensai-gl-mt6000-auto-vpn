-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-158 neuro: the PURE part. Python twin: py/ov_neuro.py (the reference: read its header). Same order of additions.
-- A missing fact is nil. Weights, signs and base are arrays.
--   M.out_step(o,f) M.late_step(s,f) -> state, finished; M.label M.rule_p M.cnt_new M.cnt_age M.cnt_add M.bandit_p M.signs M.net_p
--   M.seed_weights M.learn M.whole M.brain_new M.brain_ok M.brain_newest M.brain_check
local M={}
local floor=math.floor
M.LATE,M.DEAD_AT,M.SEEN,M.CAP=127,180,120,300
M.HOUR=0.8908987181403393
M.DAY_HOUR=0.9715319411536059
M.NW,M.NSIGN,M.NHID,M.SIGNS_REV=61,8,6,1
M.RATE,M.SHRINK,M.DUEL_NEED,M.MARGIN=0.02,0.0001,20,0.95

local function num(v,lo,hi) return type(v)=='number' and v==v and (lo or -1e15)<=v and v<=(hi or 1e15) end
local function clamp(v,lo,hi)
  if not num(v) or v<lo then return lo end
  if v>hi then return hi end
  return v
end
M.num,M.clamp=num,clamp
local function copy(t) local o={};for k,v in pairs(t) do o[k]=v end;return o end

function M.out_step(o,f)
  local now,ok=f.now,f.ok
  if o==nil then
    if ok==false and f.wan~=false then
      return {ep=f.ep,t=now,last=now,was=false,dead=f.dead and now or nil,unk=0,shut=false},nil
    end
    return nil,nil
  end
  local step=now-o.last
  if step<0 then
    if o.shut or o.dead==nil then return nil,nil end
    local d=copy(o);d.void='clock';return nil,d
  end
  if o.shut then
    if ok==true then return nil,nil end
    local d=copy(o);d.last=now;return d,nil
  end
  o=copy(o);o.last=now
  if ok==nil or o.was==nil then o.unk=o.unk+step end
  o.was=ok
  if f.wan==false then
    if o.dead==nil then return nil,nil end
    local d=copy(o);d.void='wan';return nil,d
  end
  if f.dead and o.dead==nil then o.dead=now end
  if ok==true then
    if o.dead==nil then return nil,nil end
    local d=copy(o);d.back=now;d.dark=math.min(now-o.t,M.CAP);return nil,d
  end
  if o.dead~=nil and now-o.t>=M.CAP then
    local d=copy(o);d.dark=M.CAP
    local s=copy(o);s.shut=true
    return s,d
  end
  return o,nil
end

function M.late_step(s,f)
  s=s and copy(s) or {}
  local now,w,age,tx=f.now,s.w,f.age,f.tx
  if w==nil then
    if not num(age) or age<M.SEEN or age>=M.DEAD_AT or not num(tx) then return s,nil end
    local base=s.base
    if base==nil or base[1]~=f.gen or tx<base[2] then base={f.gen,tx};s.base=base end
    if age>=M.LATE and f.gen~=s.done and f.ok==true and f.wan~=false and tx>base[2] then
      s.done=f.gen
      s.w={gen=f.gen,t=now,last=now,age=age,spare=f.spare}
    end
    return s,nil
  end
  local step,void=now-w.last,nil
  w=copy(w);w.last=now
  if step<0 or step>60 then void='clock'
  elseif f.wan==false and w.broke==nil then void='wan'
  elseif now-w.t<=M.SEEN and w.broke==nil then
    if f.out~=nil then w.broke,w.ep=now,f.out
    elseif f.other then void='other'
    elseif w.came==nil and f.gen~=w.gen then w.came=now end
  end
  if void or now-w.t>=M.SEEN then
    s.w=nil
    w.void=void
    return s,w
  end
  s.w=w
  return s,nil
end

function M.label(t0,empty,first)
  if not num(t0) then return nil end
  if num(first) and first-t0<=10 then return 1 end
  if num(empty) and empty-t0>=10 then return 0 end
  return nil
end

function M.rule_p(score,low,cal)
  if not num(score,0) then score=8 end
  if not (type(cal)=='table' and #cal==2 and num(cal[1],-10,10) and num(cal[2],-10,10)) then cal={0,1} end
  local p=clamp(1-(score-0.5)/29.5,0.02,0.98)
  if low and p>0.2 then p=0.2 end
  return clamp(cal[1]+cal[2]*p,0.02,0.98)
end

function M.cnt_new(now) return {a=0,b=0,mark=now} end
function M.cnt_age(c,now,keep)
  keep=keep or M.HOUR
  local n=(num(now) and num(c.mark)) and floor((now-c.mark)/3600) or -1
  if n<0 or n>60 then c.a,c.b,c.mark=0,0,now
  else
    for _=1,n do c.a,c.b=c.a*keep,c.b*keep end
    c.mark=c.mark+n*3600
  end
  return c
end
function M.cnt_add(c,y)
  if y==1 then c.a=c.a+1 elseif y==0 then c.b=c.b+1 end
  return c
end
function M.bandit_p(c,all)
  local mid=(all.a+1)/(all.a+all.b+2)
  return clamp((c.a+2*mid)/(c.a+c.b+2),0.02,0.98)
end

local function T(z)
  if z<=-3 then return -1 end
  if z>=3 then return 1 end
  return z*(27+z*z)/(27+9*z*z)
end
local function P(z) return clamp(0.5+0.5*T(z/2),0.02,0.98) end
local function slope(z)
  if z<=-3 or z>=3 then return 0 end
  local u,v=z*(27+z*z),27+9*z*z
  return ((27+3*z*z)*v-u*18*z)/(v*v)
end
M.T,M.P=T,P

local function forward(w,x)
  local zs,hs,k={},{},0
  for j=1,M.NHID do
    local s=0
    for i=1,M.NSIGN do s=s+w[k+i]/4096*x[i] end
    zs[j]=s+w[k+M.NSIGN+1]/4096
    hs[j]=T(zs[j])
    k=k+M.NSIGN+1
  end
  local s=0
  for j=1,M.NHID do s=s+w[k+j]/4096*hs[j] end
  return zs,hs,s+w[k+M.NHID+1]/4096
end

M.forward=forward

local function array(t,n,lo,hi)
  if type(t)~='table' or #t~=n then return false end
  local c=0
  for _ in pairs(t) do c=c+1 end
  if c~=n then return false end
  for i=1,n do if not num(t[i],lo,hi) then return false end end
  return true
end
local function nums_ok(w) return array(w,M.NW,-32767,32767) end
local function weights_ok(w)
  if not nums_ok(w) then return false end
  for i=1,M.NW do if w[i]~=floor(w[i]) then return false end end
  return true
end
local function signs_ok(x) return array(x,M.NSIGN,-1,1) end
M.nums_ok,M.weights_ok,M.signs_ok=nums_ok,weights_ok,signs_ok

function M.net_p(w,x)
  if not nums_ok(w) or not signs_ok(x) then return nil end
  local _,_,z=forward(w,x)
  return P(z)
end

function M.signs(f)
  if type(f)~='table' then return nil end
  for _,k in ipairs({'h6','h24'}) do
    local c=f[k]
    if type(c)~='table' or not num(c.a,0) or not num(c.b,0) then return nil end
  end
  local near,bad,n=f.near,f.near_bad,f.n
  if not num(near,0) or not num(bad,0,near) or not num(n,0) then return nil end
  local function share(c) return 2*(c.a+1)/(c.a+c.b+2)-1 end
  local function far(t) if not num(t,0) then return 1 end return (t-1800)/(t+1800) end
  local function loss(v) if not num(v,0,100) then return 0 end return v/50-1 end
  local x={share(f.h6),share(f.h24),far(f.ok_age),far(f.bad_age),loss(f.loss),loss(f.loss0),2*(bad+0.2)/(near+1)-1,n<3 and 1 or -1}
  for i=1,M.NSIGN do x[i]=floor(clamp(x[i],-1,1)*10000+0.5)/10000 end
  return x
end

function M.seed_weights(seed)
  local a=num(seed,0) and floor(seed)%65537 or 1
  local out={}
  for i=1,M.NW do
    a=(a*75+74)%65537
    out[i]=a%4097-2048
  end
  return out
end

function M.learn(w,x,y,rate)
  rate=rate==nil and M.RATE or rate
  if not nums_ok(w) or not signs_ok(x) or (y~=0 and y~=1) or not num(rate,0,1) then return nil end
  local zs,hs,z=forward(w,x)
  local out=0.5+0.5*T(z/2)
  local g=(out-y)*rate
  local v={}
  for i=1,M.NW do v[i]=w[i]/4096 end
  local n=M.NSIGN+1
  local o=M.NHID*n
  for j=1,M.NHID do
    local k=(j-1)*n
    local back=g*v[o+j]*slope(zs[j])
    v[o+j]=v[o+j]-(g*hs[j]+rate*M.SHRINK*v[o+j])
    for i=1,M.NSIGN do v[k+i]=v[k+i]-(back*x[i]+rate*M.SHRINK*v[k+i]) end
    v[k+n]=v[k+n]-back
  end
  v[o+M.NHID+1]=v[o+M.NHID+1]-g
  for i=1,M.NW do v[i]=clamp(v[i]*4096,-32767,32767) end
  return v
end

function M.whole(w)
  local o={}
  for i=1,#w do o[i]=floor(clamp(w[i],-32767,32767)+0.5) end
  return o
end

local DUEL={'n0','n1','rule','champ','prev','student'}
local function duel() return {n0=0,n1=0,rule=0,champ=0,prev=0,student=0} end

function M.brain_new(seed)
  return {v=1,signs=M.SIGNS_REV,gen=0,learned=0,student=M.seed_weights(seed==nil and 1 or seed),duel=duel()}
end

function M.brain_ok(b)
  if type(b)~='table' or b.v~=1 or b.signs~=M.SIGNS_REV then return false end
  if not num(b.gen,0) or not num(b.learned,0) or not nums_ok(b.student) then return false end
  if b.champ~=nil and not weights_ok(b.champ) then return false end
  if b.prev~=nil and not weights_ok(b.prev) then return false end
  if b.base~=nil and not num(b.base,0,b.learned) then return false end
  if type(b.duel)~='table' then return false end
  for _,k in ipairs(DUEL) do if not num(b.duel[k],0) then return false end end
  return true
end

local function rank(b,c)  -- b learned more of its OWN than c (see py)
  local x,y=b.learned-(b.base or 0),c.learned-(c.base or 0)
  return x>y or (x==y and b.gen>c.gen)
end

function M.brain_newest(copies)
  local best
  -- the list may have holes (a place that could not be read): walk every key in order
  local keys={}
  for k in pairs(copies) do keys[#keys+1]=k end
  table.sort(keys)
  for _,k in ipairs(keys) do
    local b=copies[k]
    if M.brain_ok(b) and (best==nil or rank(b,best)) then best=b end
  end
  return best
end

function M.brain_check(b,x,y,rule,lab)
  if lab or (y~=0 and y~=1) or not num(rule,0,1) or not signs_ok(x) or not M.brain_ok(b) then return b,nil end
  local p={rule=rule,student=M.net_p(b.student,x),champ=rule,prev=rule}
  if b.champ~=nil then p.champ=M.net_p(b.champ,x) end
  if b.prev~=nil then p.prev=M.net_p(b.prev,x) end
  local d=copy(b.duel)
  local c=y==1 and 'n1' or 'n0'
  d[c]=d[c]+1
  for _,k in ipairs({'rule','champ','prev','student'}) do d[k]=d[k]+(p[k]-y)*(p[k]-y) end
  b=copy(b)
  b.duel,b.student,b.learned=d,M.learn(b.student,x,y),b.learned+1
  if d.n0<M.DUEL_NEED or d.n1<M.DUEL_NEED then return b,nil end
  local event
  if d.student<M.MARGIN*d.rule and d.student<M.MARGIN*d.champ and d.student<M.MARGIN*d.prev then  -- see py
    b.champ,b.prev,b.gen=M.whole(b.student),b.champ,b.gen+1
    event='promote'
  elseif b.champ~=nil and b.prev~=nil and d.prev<d.champ and d.prev<d.rule then
    b.champ,b.prev,b.gen=b.prev,nil,b.gen+1
    event='back'
  elseif b.champ~=nil and d.rule<d.champ then  -- worse than the plain rule (see py)
    b.champ,b.prev,b.gen=nil,nil,b.gen+1
    event='drop'
  end
  b.duel=duel()
  return b,event
end
return M
