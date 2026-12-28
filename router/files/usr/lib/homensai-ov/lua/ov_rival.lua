-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-161: team B, the net that competes with ov_council and tunes the parameter of every method, the PURE part. Python twin:
-- py/ov_rival.py (the reference: read its header). Same order of additions. A list of copies: 1 centre, 2 half, 3 double, 4 / 5 caution.
local O=require('ov_council')
local N=require('ov_neuro')
local M={RATE=0.5,SHARE=0.01,GAIN=4,WIN=0.5,MOVE_NEED=30,HOURS={24,1,512},ELO={0.075,0.01,0.6},KEEP={32,4,512},CARE={4,0.5,64},NEED=100,FORGET=0.999,BACK=40}
local floor,num,clamp,min=math.floor,N.num,N.clamp,math.min
local STEP={1,0.5,2}

local function start(n) local o={0.5};for i=2,n do o[i]=0.5/(n-1) end;return o end
function M.tuner(values,copies) return {c=values,w=start(copies),k=0,mv=0} end
function M.tune(t,loss)
  local n,w,s=#t.w,{},0
  for i=1,n do
    local q=t.w[i]*(1-M.RATE*loss[i])
    w[i]=q
    s=s+q
  end
  local b=start(n)
  for i=1,n do t.w[i]=(1-M.SHARE)*w[i]/s+M.SHARE*b[i] end
  t.k=t.k+1
  if t.k<M.MOVE_NEED then return nil end
  for i=2,n do if t.w[i]>=M.WIN then return i end end
end
local function moved(t,at,v,lim)
  if v<lim[2] or v>lim[3] then return false end
  t.c[at]=v
  t.w,t.k,t.mv=start(#t.w),0,t.mv+1
  return true
end
local function twin(x) if type(x)=='table' then return {x[1],x[2]} end;return x end
local function shift(q,i) if i==2 then return {q[2],twin(q[2]),q[1]} end;return {q[3],q[1],twin(q[3])} end
local function three() return {{0,0},{0,0},{0,0}} end

function M.judge() return {n=0,d=0,v=0,on=false} end
function M.judged(j,a,b)
  local e=a-b
  j.n=j.n+1
  j.d=j.d*M.FORGET+e
  j.v=j.v*M.FORGET+e*e
  if j.n>=M.NEED then
    if not j.on and j.d>0 and j.d*j.d>9*j.v then j.on=true
    elseif j.on and j.d<0 and j.d*j.d>4*j.v then j.on=false end
  end
end
function M.new()
  local t,w={},{}
  for i=1,O.NN do t[i],w[i]=M.tuner({M.KEEP[1],M.CARE[1]},5),1/3 end
  return {mem=M.tuner({M.HOURS[1]},3),elo=M.tuner({M.ELO[1]},3),srv={},back={},jc=M.judge(),al={t=t,tab={},w=w,b=0},ja=M.judge()}
end

function M.srv_new(who,hour) return {who=who,h=hour,q=hour,m=three(),e={0,0,0}} end
function M.srv_age(r,s,hour)
  local n=hour-s.h
  if n<=0 then return s end
  if hour-s.q>O.OLD then return M.srv_new(s.who,hour) end
  for i,x in ipairs(s.m) do
    local q=r.mem.c[1]*STEP[i]
    local k=q/(q+1)
    for _=1,n do x[1],x[2]=x[1]*k,x[2]*k end
  end
  s.h=hour
  return s
end
function M.opinions(s)
  local o={}
  for i=1,3 do o[i]=O.part(s.m[i][1],s.m[i][2]);o[3+i]=s.e[i] end
  return o
end
function M.vote(r,op,slot)
  local a,b=0,0
  for i=1,3 do
    a=a+r.mem.w[i]*op[i]
    b=b+r.elo.w[i]*op[3+i]
  end
  return 0.7*a+O.ELO*b+O.SLOT*slot
end
local function wrong(d) return d>1e-9 and 0 or d<-1e-9 and 1 or 0.5 end

function M.checked(r,sid,who,y,now,hour,slot,va)
  local s=r.srv[sid]
  if s==nil or s.who~=who then s=M.srv_new(who,hour) end
  s=M.srv_age(r,s,hour)
  r.srv[sid]=s
  local op=M.opinions(s)
  local vb=M.vote(r,op,slot)
  local near,ids={},{}
  for _,x in ipairs(r.back) do
    if now-x.t<=O.NEAR and x.sid~=sid then
      if near[x.sid]==nil then ids[#ids+1]=x.sid end
      near[x.sid]=x
    end
  end
  table.sort(ids)
  local loss,la,lb,n,won={0,0,0,0,0,0},0,0,0,0
  for _,k in ipairs(ids) do
    local x=near[k]
    won=won+x.y
    if x.y~=y then
      n=n+1
      local g=y==1 and 1 or -1
      for i=1,6 do loss[i]=loss[i]+wrong(g*(op[i]-x.op[i])) end
      la=la+wrong(g*(va-x.va))
      lb=lb+wrong(g*(vb-x.vb))
    end
  end
  s.q=hour
  r.back[#r.back+1]={t=now,sid=sid,y=y,op=op,vb=vb,va=va}
  while #r.back>M.BACK do table.remove(r.back,1) end
  local at=y==1 and 1 or 2
  for _,x in ipairs(s.m) do x[at]=x[at]+1 end
  if #ids>0 then
    local w=y-min(0.98,(won+1)/(#ids+1.3))
    for i=1,3 do s.e[i]=clamp(s.e[i]+r.elo.c[1]*STEP[i]*w,-1,1) end
  end
  if n>0 then
    M.judged(r.jc,la/n,lb/n)
    for _,q in ipairs({{'mem',0,M.HOURS,'m'},{'elo',3,M.ELO,'e'}}) do
      local t,a=r[q[1]],q[2]
      local i=M.tune(t,{loss[a+1]/n,loss[a+2]/n,loss[a+3]/n})
      if i~=nil and moved(t,1,t.c[1]*STEP[i],q[3]) then
        for _,x in pairs(r.srv) do x[q[4]]=shift(x[q[4]],i) end
        r.back={}  -- the kept opinions belong to the old copies
      end
    end
  end
end

function M.alarm_p(r,keys,mid)
  local a=r.al
  local z,ops,ms=a.b+4*(2*mid-1),{},{}
  for i=1,O.NN do
    local t=a.t[i]
    local c,q=a.tab[keys[i]] or three(),t.c[2]
    local op={}
    for k,x in ipairs({{c[1],q},{c[2],q},{c[3],q},{c[1],q/2},{c[1],q*2}}) do op[k]=(x[1][1]+x[2]*mid)/(x[1][1]+x[1][2]+x[2]) end
    local m=0
    for k=1,5 do m=m+t.w[k]*op[k] end
    ops[i],ms[i]=op,m
    z=z+8*a.w[i]*(m-mid)
  end
  return N.P(z),ops,ms
end
function M.alarm_learn(r,keys,got,mid,y,pa)
  local p,ops,ms=got[1],got[2],got[3]
  local a=r.al
  M.judged(r.ja,(pa-y)*(pa-y),(p-y)*(p-y))
  local g=(p-y)*O.LEARN
  a.b=clamp(a.b-g*2,-4,4)
  local at=y==1 and 1 or 2
  for i=1,O.NN do
    a.w[i]=clamp(a.w[i]-g*8*(ms[i]-mid),-4,4)
    local t,c=a.t[i],a.tab[keys[i]]
    if c==nil then c=three();a.tab[keys[i]]=c end
    local n=t.c[1]
    for k,x in ipairs(c) do
      local f=1-1/(n*STEP[k])
      x[1],x[2]=x[1]*f,x[2]*f
      x[at]=x[at]+1
    end
    local l,loss,low={},{}
    for k,v in ipairs(ops[i]) do
      l[k]=(v-y)*(v-y)
      if low==nil or l[k]<low then low=l[k] end
    end
    for k,v in ipairs(l) do loss[k]=min(1,M.GAIN*(v-low)) end  -- only the difference between the copies teaches (see py)
    local j=M.tune(t,loss)
    if j==2 or j==3 then
      if moved(t,1,n*STEP[j],M.KEEP) then
        local head,ks=string.format('%d:',i-1),{}
        for k in pairs(a.tab) do if string.sub(k,1,#head)==head then ks[#ks+1]=k end end
        for _,k in ipairs(ks) do a.tab[k]=shift(a.tab[k],j) end
      end
    elseif j~=nil then moved(t,2,t.c[2]*(j==4 and 0.5 or 2),M.CARE) end
  end
  while true do
    local ks={}
    for k in pairs(a.tab) do ks[#ks+1]=k end
    if #ks<=O.TAB_MAX then break end
    table.sort(ks)
    local best,low
    for _,k in ipairs(ks) do
      local s=a.tab[k][3][1]+a.tab[k][3][2]
      if low==nil or s<low then best,low=k,s end
    end
    a.tab[best]=nil
  end
end

local function six(v)
  if type(v)~='table' then return O.r6(v) end
  local o={}
  for i,x in ipairs(v) do o[i]=six(x) end
  return o
end
local function t6(t) return {c=six(t.c),w=six(t.w),k=t.k,mv=t.mv} end
local function j6(j) return {n=j.n,d=O.r6(j.d),v=O.r6(j.v),on=j.on} end
function M.packed(r)
  local a,srv,ts,tab=r.al,{},{},{}
  for k,s in pairs(r.srv) do srv[k]={who=s.who,h=s.h,q=s.q,m=six(s.m),e=six(s.e)} end
  for i,t in ipairs(a.t) do ts[i]=t6(t) end
  for k,c in pairs(a.tab) do tab[k]=six(c) end
  return {v=1,mem=t6(r.mem),elo=t6(r.elo),jc=j6(r.jc),ja=j6(r.ja),srv=srv,al={t=ts,tab=tab,w=six(a.w),b=O.r6(a.b)}}
end

local function nums(l,n,lo,hi)
  if type(l)~='table' or #l~=n then return nil end
  local o={}
  for i=1,n do if not num(l[i],lo,hi) then return nil end;o[i]=l[i] end
  return o
end
local function t_read(t,lims,copies)
  local c=assert(nums(t.c,#lims))
  for i,q in ipairs(lims) do assert(num(c[i],q[2],q[3])) end
  local w,s=assert(nums(t.w,copies,0,1)),0
  for _,x in ipairs(w) do s=s+x end
  assert(s>=0.9 and s<=1.1 and num(t.k,0) and num(t.mv,0))
  return {c=c,w=w,k=floor(t.k),mv=floor(t.mv)}
end
local function j_read(j)
  assert(num(j.n,0) and num(j.d,-1e6,1e6) and num(j.v,0,1e6) and type(j.on)=='boolean')
  return {n=floor(j.n),d=j.d,v=j.v,on=j.on}
end
local function three_read(m)
  assert(type(m)=='table' and #m==3)
  local o={}
  for i=1,3 do o[i]=assert(nums(m[i],2,0,1e6)) end
  return o
end
function M.read(doc)
  if type(doc)~='table' or doc.v~=1 then return M.new() end
  local ok,got=pcall(function()
    local r,a=M.new(),doc.al
    r.mem,r.elo=t_read(doc.mem,{M.HOURS},3),t_read(doc.elo,{M.ELO},3)
    r.jc,r.ja=j_read(doc.jc),j_read(doc.ja)
    for k,s in pairs(doc.srv) do
      assert(type(k)=='string' and type(s.who)=='string' and #s.who<=O.WHO_MAX and num(s.h,0) and num(s.q,0))
      r.srv[k]={who=s.who,h=floor(s.h),q=floor(s.q),m=three_read(s.m),e=assert(nums(s.e,3,-1,1))}
    end
    assert(#a.t==O.NN and num(a.b,-4,4))
    local ts,tab={},{}
    for i,t in ipairs(a.t) do ts[i]=t_read(t,{M.KEEP,M.CARE},5) end
    for k,c in pairs(a.tab) do assert(type(k)=='string');tab[k]=three_read(c) end
    r.al={t=ts,tab=tab,w=assert(nums(a.w,O.NN,-4,4)),b=a.b}
    return r
  end)
  return ok and got or M.new()
end
function M.tuned(t)
  local w,c=t.w,t.c
  if #c==1 then return {c[1]*(w[1]+w[2]/2+w[3]*2)} end
  return {c[1]*(w[1]+w[2]/2+w[3]*2+w[4]+w[5]),c[2]*(w[1]+w[2]+w[3]+w[4]/2+w[5]*2)}
end
return M
