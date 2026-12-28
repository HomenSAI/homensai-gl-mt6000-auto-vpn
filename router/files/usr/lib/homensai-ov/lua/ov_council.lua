-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-161 council: the scientific methods as neurons, the PURE part. Python twin: py/ov_council.py (the reference: read its
-- header). Same order of additions. A missing fact is nil. A pair of counters = {answers / outages, the others}.
local N=require('ov_neuro')
local M={}
local floor,num,clamp=math.floor,N.num,N.clamp
M.KEEP={0.5,0.8908987181403393,0.9715319411536059,0.9928057204912689}
M.SHARE={0.1,0.2,0.2,0.2}
M.ELO,M.SLOT,M.ELO_STEP,M.SLOT_KEEP=0.3,0.1,0.075,0.97
M.OLD,M.NEAR,M.STEP,M.WHO_MAX=720,300,20,300

local function pairs0(n) local o={};for i=1,n do o[i]={0,0} end;return o end
function M.vote_new(who,hour) return {who=who,h=hour,q=hour,c=pairs0(#M.KEEP),e=0,s=pairs0(6)} end
function M.vote_age(v,hour)
  local n=hour-v.h
  if n<=0 then return v end
  if hour-v.q>M.OLD then return M.vote_new(v.who,hour) end
  for i,c in ipairs(v.c) do
    local k=M.KEEP[i]
    for _=1,n do c[1],c[2]=c[1]*k,c[2]*k end
  end
  v.h=hour
  return v
end
local function part(a,b) return 2*(a+1.6)/(a+b+2)-1.6 end
M.part=part
local function slot(v,hour) return v.s[floor(hour/4)%6+1] end
function M.vote(v,hour)
  local s=0
  for i,c in ipairs(v.c) do s=s+M.SHARE[i]*part(c[1],c[2]) end
  s=s+M.ELO*v.e
  local c=slot(v,hour)
  return s+M.SLOT*part(c[1],c[2])
end
function M.slot(v,hour) local c=slot(v,hour);return part(c[1],c[2]) end  -- the opinion of the hour of the day
function M.vote_round(x) return floor(x*M.STEP+0.5)/M.STEP end
function M.vote_add(v,y,near,hour)
  local at=y==1 and 1 or 2
  v.q=hour
  for _,c in ipairs(v.c) do c[at]=c[at]+1 end
  if #near>0 then
    local s=0
    for _,q in ipairs(near) do s=s+q end
    v.e=clamp(v.e+M.ELO_STEP*(y-math.min(0.98,(s+1)/(#near+1.3))),-1,1)
  end
  local c=slot(v,hour)
  c[1],c[2]=c[1]*M.SLOT_KEEP,c[2]*M.SLOT_KEEP
  c[at]=c[at]+1
  return v
end

M.NEURONS={'age','server','tunnel','misses','shock','loss','rtt','others','hour','proto','chain','level'}
M.NN=#M.NEURONS
M.WAIT,M.TAB_KEEP,M.ALL_KEEP,M.PRIOR,M.LEARN,M.TAB_MAX=10,0.97,0.99,4,0.05,200
local function cut(v,marks)
  local n=0
  for _,m in ipairs(marks) do if v>=m then n=n+1 end end
  return n
end
local function age_of(age)
  if age<600 then return 0 end
  local turn=age-floor(age/7200)*7200
  if age>3600 and (turn<180 or turn>7020) then return 2 end
  return age<6600 and 1 or 3
end
function M.alarm_keys(f)
  local slow,out=f.slow,f.out
  local b={f.age==nil and 9 or age_of(f.age),f.sid,f.tid,cut(f.hour,{1,3,8}),out==nil and 3 or cut(out,{300,3600,21600}),cut(f.lost,{2,6,30}),
    slow==nil and 9 or cut(f.fast/math.max(slow,5),{0.9,1.1,1.3}),f.bad==0 and 0 or (f.bad*2<f.of and 1 or 2),f.slot,f.proto,f.last,
    slow==nil and 9 or cut(slow,{40,60,100})}
  local o={}
  for i=1,M.NN do o[i]=string.format('%d:%s',i-1,type(b[i])=='number' and string.format('%d',b[i]) or b[i]) end
  return o
end
function M.alarm_new()
  local w={}
  for i=1,M.NN do w[i]=1/3 end
  return {w=w,b=0,all={0,0},tab={},n=0,hit=0,err=0,plain=0}
end
-- -> p of an outage, the opinion of every neuron, the plain share of outages
function M.alarm_p(al,keys)
  local mid=(al.all[1]+1)/(al.all[1]+al.all[2]+2)
  local ps,z={},al.b+4*(2*mid-1)
  for i=1,M.NN do
    local c=al.tab[keys[i]] or {0,0}
    local p=(c[1]+M.PRIOR*mid)/(c[1]+c[2]+M.PRIOR)
    ps[i]=p
    z=z+8*al.w[i]*(p-mid)
  end
  return N.P(z),ps,mid
end
function M.alarm_learn(al,keys,got,y)  -- got = {p, ps, mid} said BEFORE the answer
  local p,ps,mid=got[1],got[2],got[3]
  al.n,al.hit=al.n+1,al.hit+y
  al.err=al.err+(p-y)*(p-y)
  al.plain=al.plain+(mid-y)*(mid-y)
  local g=(p-y)*M.LEARN
  local at=y==1 and 1 or 2
  for i=1,M.NN do
    al.w[i]=clamp(al.w[i]-g*8*(ps[i]-mid),-4,4)
    local c=al.tab[keys[i]]
    if c==nil then c={0,0};al.tab[keys[i]]=c end
    c[1],c[2]=c[1]*M.TAB_KEEP,c[2]*M.TAB_KEEP
    c[at]=c[at]+1
  end
  al.b=clamp(al.b-g*2,-4,4)
  local a=al.all
  a[1],a[2]=a[1]*M.ALL_KEEP,a[2]*M.ALL_KEEP
  a[at]=a[at]+1
  while true do
    local ks={}
    for k in pairs(al.tab) do ks[#ks+1]=k end
    if #ks<=M.TAB_MAX then break end
    table.sort(ks)
    local best,low
    for _,k in ipairs(ks) do
      local c=al.tab[k]
      if low==nil or c[1]+c[2]<low then best,low=k,c[1]+c[2] end
    end
    al.tab[best]=nil
  end
  return al
end

function M.r6(v) return floor(v*1000000+0.5)/1000000 end
local r6=M.r6
local function list6(l) local o={};for i,x in ipairs(l) do o[i]=r6(x) end;return o end
local function lists6(l) local o={};for i,x in ipairs(l) do o[i]=list6(x) end;return o end
function M.packed(votes,al)
  local vs,tab={},{}
  for k,v in pairs(votes) do vs[k]={who=v.who,h=v.h,q=v.q,e=r6(v.e),c=lists6(v.c),s=lists6(v.s)} end
  for k,c in pairs(al.tab) do tab[k]=list6(c) end
  return {v=1,votes=vs,alarm={w=list6(al.w),b=r6(al.b),all=list6(al.all),n=al.n,hit=al.hit,err=r6(al.err),plain=r6(al.plain),tab=tab}}
end
local function pairs_ok(x,n)
  if type(x)~='table' or #x~=n then return nil end
  local o={}
  for i=1,n do
    local c=x[i]
    if not (type(c)=='table' and #c==2 and num(c[1],0,1e6) and num(c[2],0,1e6)) then return nil end
    o[i]={c[1],c[2]}
  end
  return o
end
function M.votes_read(doc)
  local o={}
  local d=type(doc)=='table' and doc.v==1 and type(doc.votes)=='table' and doc.votes or {}
  for k,v in pairs(d) do
    if type(k)=='string' and type(v)=='table' and type(v.who)=='string' and #v.who<=M.WHO_MAX and num(v.h,0) and num(v.q,0) and num(v.e,-1,1) then
      local c,s=pairs_ok(v.c,#M.KEEP),pairs_ok(v.s,6)
      if c and s then o[k]={who=v.who,h=floor(v.h),q=floor(v.q),c=c,e=v.e,s=s} end
    end
  end
  return o
end
function M.alarm_read(doc)
  local a=type(doc)=='table' and doc.v==1 and doc.alarm or nil
  if type(a)~='table' or type(a.w)~='table' or #a.w~=M.NN then return M.alarm_new() end
  local w={}
  for i=1,M.NN do if not num(a.w[i],-4,4) then return M.alarm_new() end;w[i]=a.w[i] end
  local all=pairs_ok({a.all},1)
  if not all or not num(a.b,-4,4) then return M.alarm_new() end
  for _,k in ipairs({'n','hit','err','plain'}) do if not num(a[k],0) then return M.alarm_new() end end
  local tab={}
  for k,c in pairs(type(a.tab)=='table' and a.tab or {}) do
    local p=pairs_ok({c},1)
    if not p then return M.alarm_new() end
    tab[k]=p[1]
  end
  return {w=w,b=a.b,all=all[1],tab=tab,n=floor(a.n),hit=floor(a.hit),err=a.err,plain=a.plain}
end
return M
