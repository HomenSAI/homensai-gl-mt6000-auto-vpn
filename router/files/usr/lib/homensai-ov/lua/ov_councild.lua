-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a13-161 council: the DAEMON side. Python twin: py/ov_councild.py (the reference: read its header). Its state lives in the
-- memory m of ov_neurod, which saves it and catches every fault.
local O=require('ov_council')
local R=require('ov_rival')
local N=require('ov_neuro')
local Codes=require('ov_codes')
local json=require('cjson')
local M={SETTINGS={council=1},MIN={},MAX={council=1},KEYS={'council'},ALOG=60,LOST_S=600,SRV_MAX=200}
local floor=math.floor
local function r2(v) return floor(v*100+0.5)/100 end
local function r2s(l) local o={};for i=1,#l do o[i]=r2(l[i]) end;return o end
local function hour(app) return floor(app.ctx:wall()/3600) end

local function alog_read(rows)
  if type(rows)~='table' then return {} end
  local o={}
  for i=math.max(1,#rows-M.ALOG+1),#rows do
    local r=rows[i]
    if not (type(r)=='table' and N.num(r.t,0) and type(r.c)=='string' and type(r.s)=='string' and (r.y==0 or r.y==1) and N.num(r.p,0,1) and N.num(r.r,0,1)
      and N.num(r.m,0,1) and type(r.o)=='table' and #r.o==O.NN) then return {} end
    for j=1,O.NN do if not N.num(r.o[j],0,1) then return {} end end
    o[#o+1]={t=r.t,c=r.c,s=r.s,y=r.y,p=r.p,m=r.m,o=r.o,r=r.r}
  end
  return o
end

function M.setup(m,doc)
  local d=type(doc)=='table' and doc.council or nil
  m.votes,m.alarm,m.alog,m.car=O.votes_read(d),O.alarm_read(d),alog_read(type(doc)=='table' and doc.alog or nil),{}
  m.rival=R.read(type(doc)=='table' and doc.rival or nil)
end
function M.extra(m) return {council=O.packed(m.votes,m.alarm),alog=m.alog,rival=R.packed(m.rival)} end

function M.checked(app,m,sid,who,y,now)
  local h=hour(app)
  local near,ks={},{}
  for _,r in ipairs(m.recent) do
    if now-r[1]<=O.NEAR and r[2]~=sid then
      if near[r[2]]==nil then ks[#ks+1]=r[2] end
      near[r[2]]=r[3]
    end
  end
  table.sort(ks)
  local l={}
  for i,k in ipairs(ks) do l[i]=near[k] end
  local v=m.votes[sid]
  if v==nil or v.who~=who then v=O.vote_new(who,h) end
  v=O.vote_age(v,h)
  R.checked(m.rival,sid,who,y,now,h,O.slot(v,h),O.vote(v,h))  -- both opinions are taken BEFORE the lesson
  m.votes[sid]=O.vote_add(v,y,l,h)
  while true do  -- the longest silent one goes (see py)
    local n,best=0
    for k,q in pairs(m.votes) do
      n=n+1
      if best==nil or q.q<m.votes[best].q or (q.q==m.votes[best].q and k<best) then best=k end
    end
    if n<=M.SRV_MAX then break end
    m.votes[best],m.rival.srv[best]=nil,nil
  end
  m.vout=nil
end

function M.prune(m,ids)
  for k in pairs(m.votes) do if not ids[k] then m.votes[k]=nil end end
  for k in pairs(m.rival.srv) do if not ids[k] then m.rival.srv[k]=nil end end
  m.vout=nil
end

function M.facts(app,m,st)
  st.votes=nil
  if app.settings.council==0 then return end
  local h=hour(app)
  if m.vout==nil or m.vout.h~=h then
    local out={}
    for sid,v in pairs(m.votes) do
      m.votes[sid]=O.vote_age(v,h)
      local x,s=O.vote(m.votes[sid],h),m.rival.srv[sid]
      if m.rival.jc.on and s~=nil then  -- team B proved that it orders them better
        s=R.srv_age(m.rival,s,h)
        m.rival.srv[sid]=s
        x=R.vote(m.rival,R.opinions(s),O.slot(m.votes[sid],h))
      end
      out[sid]=O.r6(x)
    end
    m.vout={h=h,v=out}
  end
  if next(m.vout.v)~=nil then st.votes=m.vout.v end
end

local function car(sid) return {srv=sid,lost={},opened={},last=''} end
local function keep_new(l,now,s) local o={};for _,t in ipairs(l) do if now-t>=0 and now-t<s then o[#o+1]=t end end;return o end

local function finish(app,m,tid,c,y,lab,recs)
  local p=c.pend
  c.pend=nil
  if y==nil then return end
  local g=p.got
  if not lab and not p.lab then
    R.alarm_learn(m.rival,p.keys,p.riv,g[3],y,g[1])
    O.alarm_learn(m.alarm,p.keys,g,y)
    c.last=string.sub(c.last..tostring(y),-2)
    m.alog[#m.alog+1]={t=floor(app.ctx:wall()),c=tid,s=p.sid,y=y,p=r2(g[1]),m=r2(g[3]),o=r2s(g[2]),r=r2(p.riv[1])}
    while #m.alog>M.ALOG do table.remove(m.alog,1) end
  end
  recs[#recs+1]={k='alarm',t0=r2(p.t),tid=tid,sid=p.sid,y=y,p=r2(g[1]),plain=r2(g[3]),rival=r2(p.riv[1]),keys=p.keys,lab=lab or p.lab}
end

local function keys_of(app,c,tid,sid,proto,probes,now)
  local bad,of=0,0
  for t,q in pairs(probes) do
    if t~=tid and type(q)=='table' and q.held~=true then
      of=of+1
      if q.ok~=true then bad=bad+1 end
    end
  end
  return O.alarm_keys({age=c.t0 and now-c.t0 or nil,sid=sid,tid=tid,hour=#c.opened,out=c.out and now-c.out or nil,lost=#c.lost,fast=c.fast,slow=c.slow,
    bad=bad,of=of,slot=floor(hour(app)%24/3),proto=proto,last=c.last})
end

local function str(v) if v==nil or v==json.null or v=='' or v==false then return '-' end;return tostring(v) end
function M.watch(app,m,act,probes,wan,now,lab)
  local obs=app.nl_obs
  local chans=type(obs)=='table' and type(obs.chans)=='table' and obs.chans or {}
  local void=wan==false or act.code==Codes.code('OWN-TICK-LATE')
  local dead,recs,seen,ids={},{},{},{}
  for _,d in ipairs(type(act.dead_now)=='table' and act.dead_now or {}) do if type(d)=='table' and type(d.tunnel)=='string' then dead[d.tunnel]=true end end
  for ch in pairs(chans) do ids[#ids+1]=ch end
  table.sort(ids)
  for _,ch in ipairs(ids) do
    local x=type(chans[ch])=='table' and chans[ch] or {}
    local tid=x.carrier
    if type(tid)=='string' and not seen[tid] and type(probes[tid])=='table' then
      seen[tid]=true
      local sid,p=str(x.server),probes[tid]
      local c=m.car[tid]
      if c==nil then c=car(sid);m.car[tid]=c end  -- since when it carries is not known (see py)
      local ok=p.ok==true
      c.lost,c.opened=keep_new(c.lost,now,M.LOST_S),keep_new(c.opened,now,3600)
      if dead[tid] and not void then
        if c.pend then finish(app,m,tid,c,now-c.pend.t<=O.WAIT and 1 or 0,lab,recs) end  -- a later outage is another one
        c.out=now
      elseif c.pend and (void or c.srv~=sid) then finish(app,m,tid,c,nil,lab,recs)
      elseif c.pend and now-c.pend.t>=O.WAIT then finish(app,m,tid,c,0,lab,recs) end
      if c.srv~=sid then c.srv,c.t0,c.ok,c.fast,c.slow=sid,now,nil,nil,nil end
      if void then c.ok=nil
      else
        if not ok and c.ok==true and c.pend==nil and not dead[tid] then
          local ks=keys_of(app,c,tid,sid,str(x.proto),probes,now)
          c.pend={t=now,sid=sid,keys=ks,got={O.alarm_p(m.alarm,ks)},lab=lab}
          c.pend.riv={R.alarm_p(m.rival,ks,c.pend.got[3])}
          c.opened[#c.opened+1]=now
        end
        if not ok then c.lost[#c.lost+1]=now
        elseif N.num(p.rtt,0,60000) then
          local r=p.rtt
          c.fast=c.fast==nil and r or (c.fast+r)/2
          c.slow=c.slow==nil and r or (31*c.slow+r)/32
        end
        c.ok=ok
      end
    end
  end
  for tid in pairs(m.car) do if not seen[tid] then m.car[tid]=nil end end
  return recs
end

local function tuned(t) local o=r2s(R.tuned(t));o[#o+1]=t.mv;return o end
local function duel(j) return {n=j.n,d=r2(j.d),v=r2(j.v),on=j.on} end
function M.view(doc,on)
  local d=type(doc)=='table' and doc.council or nil
  local al,votes=O.alarm_read(d),O.votes_read(d)
  local n,ks,vs=al.n,{},{}
  local b,ts=R.read(type(doc)=='table' and doc.rival or nil),{}
  for i,t in ipairs(b.al.t) do ts[i]=tuned(t) end
  for k in pairs(votes) do ks[#ks+1]=k end
  table.sort(ks)
  for i,k in ipairs(ks) do vs[i]={k,O.vote_round(O.vote(votes[k],votes[k].h))} end
  return {on=on,w=r2s(al.w),n=n,hit=al.hit,err=n>0 and O.r6(al.err/n) or json.null,plain=n>0 and O.r6(al.plain/n) or json.null,
    log=alog_read(type(doc)=='table' and doc.alog or nil),votes=vs,
    rival={mem=tuned(b.mem),elo=tuned(b.elo),al=ts,jc=duel(b.jc),ja=duel(b.ja)}}
end
return M
