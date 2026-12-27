-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 item 31: the decision of the PROVIDER level (pure). Python twin: py/ov_provctl.py (the reference: read its header -
-- G10-G24). Shared cases: tests/test_ov_prov111.py + tests/ov_stateful111.py via tests/ov_driver_prov111.lua.
--   M.decide_providers(model,st,probes,now,cfg,wan,facts) -> act, st      M.exhausted(view,s,facts,now,cfg) -> bool, info
--   M.primary_view M.reserve_view M.after_tier M.start_pending_tier M.resolve_pending_tier M.prune_tier M.ev_of M.clear_ev
local codes=require('ov_codes')
local Ctl=require('ov_ctl')
local Mo=require('ov_model')
local Pv=require('ov_prov')
local M={}
M.WAN_GRACE=10

local function C(key) return codes.code(key) end
local function num(v) return type(v)=='number' end
local function T(v)  -- Python truthiness
  if v==nil or v==false or v==0 or v=='' then return false end
  if type(v)=='table' and next(v)==nil then return false end
  return true
end
local function deepcopy(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deepcopy(x) end
  return o
end
local function copy(t) local o={};for k,v in pairs(t or {}) do o[k]=v end;return o end
local function list(t) local o={};for i,v in ipairs(t or {}) do o[i]=v end;return o end
local function contains(l,v)
  if l==nil then return false end
  for _,x in ipairs(l) do if x==v then return true end end
  return false
end
local function trunc(x) if x>=0 then return math.floor(x) end return -math.floor(-x) end
local function toint(v) if num(v) then return trunc(v) end return 0 end
local function by_id(items,i) return Mo._by_id(items,i) end
local function pair_of(model)
  for _,c in ipairs((model or {}).channels or {}) do
    if type(c)=='table' and c.role=='pair' then return c end
  end
  return nil
end
local function ovpn_ids(model)
  local o={}
  for _,e in ipairs((model or {}).openvpn or {}) do
    if type(e)=='table' and type(e.id)=='string' then o[e.id]=true end
  end
  return o
end
local function cnt(t) local n=0;for _ in pairs(t) do n=n+1 end;return n end

local function prov_of(st)
  local p=(type(st)=='table' and type(st.prov)=='table') and st.prov or {}
  local out=deepcopy(p)
  out.on=(p.on=='reserve') and 'reserve' or 'primary'
  if type(out.ret)~='table' then out.ret={} end
  if type(out.rst)~='table' then out.rst={} end
  if type(out.up)~='table' then out.up=nil end
  return out
end

local function view_strip(model,drop)
  local m=model
  local t={}
  for _,x in ipairs(m.tunnels or {}) do if not contains(drop,x.id) then t[#t+1]=x end end
  m.tunnels=t
  local o={}
  for _,e in ipairs(m.openvpn or {}) do if not contains(drop,e.id) then o[#o+1]=e end end
  m.openvpn=o
  return m
end

function M.primary_view(model,active)
  local c=pair_of(model)
  local r=(c~=nil and type(c.reserve)=='table') and c.reserve or {}
  return view_strip(Pv.tier_view(model,'primary',active),r.members or {})
end

function M.reserve_view(model,active,members)
  local c=pair_of(model)
  return view_strip(Pv.tier_view(model,'reserve',active,members),(c or {}).members or {})
end
local primary_view,reserve_view=M.primary_view,M.reserve_view

local function cfg_tier(cfg,sessions)
  local out=copy(type(cfg)=='table' and cfg or {})
  out.test='off'
  out.all_dead='killswitch'
  if sessions<2 then out.bridge='off' end
  return out
end

local FACT_MAPS={ovpn_next=true,ovpn_wait=true,ovpn_fresh=true,ovpn_untried=true,ovpn_cap=true,ovpn_busy=true,ovpn_tried=true,ovpn_silent=true}
local function facts_tier(facts,tids,drop)
  drop=drop or {}  -- review D3: only the OTHER tier's members go (a lane's entries stay; see py)
  local out={}
  local f=type(facts)=='table' and facts or {}
  for k,v in pairs(f) do
    if k=='reserve' then
    elseif k=='manual' then  -- critic -111 H2: the owner's hold of a member of THIS tier ({channel: member}, see py)
      if type(v)=='table' and v.tier==nil then
        local mh,any={},false
        for a,b in pairs(v) do if contains(tids,b) then mh[a]=b;any=true end end
        if any then out[k]=mh end
      end
    elseif type(v)=='table' and FACT_MAPS[k] then
      local o={}
      for a,b in pairs(v) do if contains(tids,a) or not contains(drop,a) then o[a]=b end end
      out[k]=o
    elseif type(v)=='table' and k=='gone' then
      local o={}
      for _,x in ipairs(v) do if contains(tids,x) or not contains(drop,x) then o[#o+1]=x end end
      out[k]=o
    else out[k]=v end
  end
  return out
end

local function is_dead(s,tid,need)
  local n=(s.fails or {})[tid]
  return toint(T(n) and n or 0)>=need
end

local function ok_now(probes,s,tid)
  local p=probes[tid]
  local ok
  if type(p)=='table' then ok=p.ok==true else ok=p==true end
  return ok and toint((s.fails or {})[tid])==0 and (s.pending or {})[tid]==nil
end

function M.exhausted(view,s,facts,now,cfg)
  cfg=Ctl._cfg_of(cfg)
  s=Ctl._st(s)
  local f=type(facts)=='table' and facts or {}
  local c=pair_of(view)
  local info={why='walk',tried_wg=0,tried_ovpn=0,seconds=0,ep=nil}
  if c==nil then return false,info end
  local mem=list(c.members)
  local ovids=ovpn_ids(view)
  local empty=#mem==0
  if not empty then
    empty=true
    for _,m in ipairs(mem) do
      local t=by_id(view.tunnels or {},m)
      if not ((t==nil or not T(t.servers)) and not ovids[m]) then empty=false end
    end
  end
  if empty then
    info.why='empty'
    return true,info
  end
  -- walkfix L2: a clock without NTP is no reason, only a clock jump's window (see py)
  if f.late==true or (f.no_penalty==true and f.jumped~=false) or s.wan=='down' or Ctl.cold(s,now,cfg) then return false,info end
  local need=cfg.fails_needed
  local eps={}
  for _,m in ipairs(mem) do
    if not is_dead(s,m,need) or (s.pending or {})[m]~=nil then return false,info end
    local ep=(s.walk_ep or {})[m]
    if num(ep) then
      if ep==now then return false,info end
      eps[#eps+1]=ep
    end
    if ovids[m] then
      if (f.ovpn_next or {})[m]==true or (f.ovpn_busy or {})[m]==true then return false,info end
      local w=(f.ovpn_wait or {})[m]
      if (f.ovpn_fresh or {})[m]==true and type(w)=='table' and #w==2 then
        local rule=Ctl.OVPN_WAIT_RULE[w[1]]
        if rule~=nil and Ctl.PACE_RULES[rule] then return false,info end
      end
      local n=(f.ovpn_tried or {})[m]
      info.tried_ovpn=info.tried_ovpn+((num(n) and n>0) and trunc(n) or 0)
    else
      local t=by_id(view.tunnels or {},m)
      if t~=nil and T(t.servers) then
        local skip=Ctl.walk_skip(s,m,now,true)  -- the Python default first=True
        local sid=Ctl.walk_pick(view,s,m,now,cfg,skip,Ctl.walk_avoid(view,m),true,true)
        if sid~=nil then return false,info end
        info.tried_wg=info.tried_wg+cnt(Ctl._walk_tried(s,m,now,cfg))
      end
    end
  end
  if #eps>0 then
    local mn=eps[1]
    for _,x in ipairs(eps) do if x<mn then mn=x end end
    info.ep=mn
    info.seconds=trunc(now-mn)
  end
  return true,info
end
local exhausted=M.exhausted

local function ev(s,key,kw)
  local e={code=C(key)}
  for k,v in pairs(kw or {}) do e[k]=v end
  s.ev=s.ev or {}
  s.ev[#s.ev+1]=e
end

local function hold_ok(model,s,c,tid)
  local h=Mo.hold_of(c)
  if h==nil then return true end
  local hs=nil
  if type(s.hold)=='table' then hs=s.hold[c.id] end
  if type(hs)=='table' and num(hs.out) then return true end
  local t=by_id(model.tunnels or {},tid)
  if t~=nil then
    local srv=by_id(model.servers or {},t.active)
    return type(srv)=='table' and srv.country==h.country
  end
  local e=by_id(model.openvpn or {},tid)
  return type(e)=='table' and e.country==h.country
end

local function tier_act(c,tid,tier,key,why,kw)
  local a={['do']='tier',channel=c.id,tunnel=tid,tier=tier,code=C(key),why=why}
  for k,v in pairs(kw or {}) do a[k]=v end
  return a
end

local function up_list(prov,r)
  local up={}
  for _,x in ipairs(prov.up or {}) do if contains(r.members or {},x) then up[#up+1]=x end end
  if #up>0 then return up end
  return list(r.keep)
end

local function flap_after(cur,cfg,base)
  local mx=cfg.return_max
  if not (num(cur) and cur>0) then cur=base end
  return math.max(cur,math.min(2*cur,mx))
end

local function prim_first(c)
  local o={}
  if c.primary~=nil then o[1]=c.primary end
  for _,x in ipairs(c.members or {}) do o[#o+1]=x end
  return o
end

function M._fresh_active(pp,m)  -- trio R9 (see py _fresh_active)
  local p=type(pp)=='table' and pp[m] or nil
  return type(p)=='table' and p.ok==true and not p.held and Ctl._fresh_answer(pp,m)  -- R10; a13-137 F4 (see py)
end

local function tier_ok(pp,s,m)  -- a13-137 F3: the one criterion of every tier move of the LAN (see py _tier_ok)
  local p=type(pp)=='table' and pp[m] or nil
  return ok_now(pp,s,m) and not (type(p)=='table' and T(p.held)) and Ctl._fresh_answer(pp,m)  -- a13-149 r3: never a held member (see py)
end
M._tier_ok=tier_ok

local function rans(pp,s,m)  -- a13-149 r3 (Codex golden #6 / #13, agent A1): answers NOW, an old miss does not count (see py _rans)
  local p=type(pp)=='table' and pp[m] or nil
  local pok
  if type(p)=='table' then pok=p.ok==true else pok=p==true end
  return pok and ((s or {}).pending or {})[m]==nil and not (type(p)=='table' and T(p.held)) and Ctl._fresh_answer(pp,m)
end
M._rans=rans

local function auto_ok(s,f,now,cfg,cold_too)  -- a13-149 r3 (Codex golden #11): the time guard of an automatic provider move (see py _auto_ok)
  local ff=type(f)=='table' and f or {}
  return not (ff.late==true or (ff.no_penalty==true and ff.jumped~=false) or s.wan=='down' or (cold_too~=true and Ctl.cold(s,now,cfg)))
end

-- a13-137 R11: failover off / hold released / reserve removed = OWNER commands (13.12, executed at once); the only AUTOMATIC
-- exception of the fresh-answer rule is a CONFIRMED-dead reserve (see py _home_pick)
function M._home_pick(c,mem,pp,s,pa)  -- trio R5 (see py _home_pick)
  local inmem={}
  for _,m in ipairs(mem or {}) do inmem[m]=true end
  local cand={}
  for _,m in ipairs(prim_first(c)) do if inmem[m] then cand[#cand+1]=m end end
  for _,m in ipairs(cand) do if not Ctl._held_out(c,m) and tier_ok(pp,s,m) then return m end end  -- a13-137 F3 (see py)
  if pa~=nil and inmem[pa] and not Ctl._held_out(c,pa) then return pa end  -- trio R6 (see py)
  for _,m in ipairs(cand) do if not Ctl._held_out(c,m) then return m end end
  return pa
end

local function to_primary(prov,now,nolit)  -- a13-148 (Codex 147 r1 #2): nolit = a rollback / the owner's release (see py lit=False)
  prov.on='primary'
  prov.mode=nil
  prov.pa=nil
  prov.mdown=nil  -- a13-124 / Nano a124 X1 (see py)
  prov.manual=nil
  prov.pref_manual=nil
  prov.since=now
  prov.said566=nil  -- a13-149 (Codex r5 #7, see py)
  if not nolit then prov.lit=now end  -- a13-146 (Codex r1 M1; see py)
end

local function reserve_live(model,c,r,prov,rp,rst,s,now)  -- a13-148 (Codex 148 r3 #3): now = skip a member whose move rolled back (see py)
  local ul=up_list(prov,r)
  local order=list(ul)
  for _,x in ipairs(r.members) do if not contains(ul,x) then order[#order+1]=x end end
  for _,m in ipairs(order) do
    local ok=tier_ok(rp,rst,m) or (now~=nil and rans(rp,rst,m))  -- a13-149 (Codex 149 r1 A2; r3 one predicate, see py)
    if (now==nil or not M._bwait(prov,m,now)) and ok and hold_ok(model,s,c,m) then return m end  -- all-variants (see py)
  end
  return nil
end
M._reserve_live=reserve_live  -- a13-149: the unit replay calls it (see py _reserve_live)

local function rwalk(model,r,prov,rst,rp,now,rcfg,fr,members,active,wan)
  local R=reserve_view(model,active,members)
  local a,rs=Ctl.decide(R,rst,rp,now,rcfg,wan~=false,fr)
  prov.rst=rs
  return a,rs
end

local function session_guard(model,r,prov,a,ovids,s)
  a.tier='reserve'
  local tid=a.tunnel
  local d=a['do']
  if not (d=='server' or d=='restart' or d=='switch') or not contains(r.members,tid) then return a end
  local up=up_list(prov,r)
  local sess=T(r.sessions) and toint(r.sessions) or 1
  if sess>=2 then
    if not contains(up,tid) then
      local nu=list(up);nu[#nu+1]=tid
      prov.up=nu
      a.up={tid}
    end
    return a
  end
  local other={}
  for _,x in ipairs(up) do if x~=tid then other[#other+1]=x end end
  if #other>0 then
    a.down=other
    if tid~=nil and ovids[tid] then
      ev(s,'OWN-PROVIDER-SESSION-SWAP',{tunnel=tid,down=table.concat(other,',')})
      prov.swap=true
    else prov.swap=nil end
  end
  prov.up={tid}
  if not contains(up,tid) then a.up={tid} end
  return a
end

function M._keep_back(prov,c,up,wg,ovids,need)  -- (see py)
  local allov=#up>0
  for _,x in ipairs(up) do if not ovids[x] then allov=false end end
  if not ((need or T(prov.swap)) and allov and #wg>0) then return nil end
  prov.up={wg[1]}
  prov.swap=nil
  return {['do']='keep',channel=c.id,tier='reserve',down=up,up={wg[1]},code=C('OWN-PROVIDER-RESERVE-DOWN'),why='keep-back'}
end

local function maintain(model,c,r,s,prov,rp,rst,rcfg,fr,now,ovids)
  local up=up_list(prov,r)
  local wg={}
  for _,x in ipairs(r.members) do if not ovids[x] then wg[#wg+1]=x end end
  if #up>0 and is_dead(rst,up[1],Ctl._cfg_of(rcfg).fails_needed) then
    local kb=M._keep_back(prov,c,up,wg,ovids)
    if kb~=nil then return kb end
  end
  local a,rs=rwalk(model,r,prov,rst,rp,now,rcfg,fr,up,up[1])
  for _,d in ipairs(a.dead_now or {}) do
    if contains(up,d.tunnel) then
      ev(s,'OWN-PROVIDER-RESERVE-DOWN',{tunnel=d.tunnel,provider=r.provider})
      prov.ready=nil
    end
  end
  if #up>0 and ok_now(rp,rs,up[1]) and not T(prov.ready) then
    prov.ready=true
    ev(s,'OWN-PROVIDER-RESERVE-READY',{tunnel=up[1],provider=r.provider})
  end
  local d=a['do']
  if d=='server' or d=='restart' or d=='switch' then
    a=copy(session_guard(model,r,prov,a,ovids,s))
    a.behind=true  -- a13-150 F4 (see py)
    if a['do']=='switch' then
      a={['do']='keep',channel=c.id,tier='reserve',up={a.tunnel},down=a.down or {},code=C('OWN-PROVIDER-RESERVE-READY'),why='keep'}
    end
    return a
  end
  return nil
end

M.SILENT_N=1  -- a13-149 (owner 21.12: one server, see py); a13-146
M.SILENT_BACK=15  -- a13-146 (see py)
M.BRIDGE_RETRY=30  -- a13-148 (Codex 148 r1 #2, see py)
function M._bwait(prov,tid,now)  -- a13-148 (Codex 148 r2 #4): an automatic move onto tid rolled back < BRIDGE_RETRY s ago (see py _bwait)
  local b=type(prov.bfail)=='table' and prov.bfail or {}  -- Codex 148 r3 #1: {member: t} (see py)
  local t=type(tid)=='string' and b[tid] or nil
  return num(t) and now-t>=0 and now-t<M.BRIDGE_RETRY
end
M.UNCONF_WAIT=30  -- a13-149 (audit A1, L-25 g, see py)
function M._unconfirmed(model,prov,r,rp,now,hosts)  -- -> {member: waited s}: the ping answers, no site has confirmed it (see py)
  local old=T(prov.unc) and prov.unc or {}
  local unc,out={},{}
  for _,m in ipairs(r.members) do
    local p=rp[m]
    local up=type(p)=='table' and p.ok==true
    if type(p)=='table' and not T(p.held) and not (up and Ctl._fresh_answer(rp,m)) then
      local sid=Ctl.standing(model,m,hosts)
      local o=old[m]
      local same=type(o)=='table' and #o==2 and o[1]==sid and num(o[2]) and o[2]<=now
      if up or same then unc[m]=same and o or {sid,now} end  -- a lost ping keeps the clock (Codex r5 #2)
      if up then out[m]=now-unc[m][2] end
    end
  end
  prov.unc=next(unc)~=nil and unc or nil
  return out
end

M.DORM_AGAIN=300  -- a13-149 (Codex r5 #1, see py)
function M._dormant(prov,r,rp,rst,fr,need,now,ra,ovids)  -- the reserve's member without a probe = dead and may be started (see py)
  local ul=up_list(prov,r)
  local miss={}
  for _,m in ipairs(r.members) do if rp[m]==nil and not contains(ul,m) then miss[#miss+1]=m end end
  if #miss==0 or ra==nil or not is_dead(rst,ra,need) or (rst.pending or {})[ra]~=nil or (fr.ovpn_busy or {})[ra]==true then return rp,fr end
  rp=copy(rp);fr=copy(fr)
  local nx=copy(fr.ovpn_next)
  for _,m in ipairs(miss) do
    rp[m]={ok=false}
    if ovids[m] then
      local t=(prov.dorm or {})[m]
      nx[m]=not (num(t) and 0<=now-t and now-t<M.DORM_AGAIN)
    end
  end
  fr.ovpn_next=nx
  return rp,fr
end

function M._next_round(prov,r,rst,now)  -- a13-150 F7: both providers dead - the reserve's servers get their turn again (see py)
  if prov.said566==nil then prov.round=nil
  elseif not num(prov.round) or prov.round>now then prov.round=now
  elseif now-prov.round>=M.DORM_AGAIN and next(type(rst.pending)=='table' and rst.pending or {})==nil then
    prov.round=now
    rst=copy(rst)
    local fa={}
    for k,v in pairs(type(rst.failed_at)=='table' and rst.failed_at or {}) do if not contains(r.members,k) then fa[k]=v end end
    rst.blocked={};rst.failed_at=fa
    prov.rst=rst
  end
  return rst
end

function M._dorm_turn(prov,a,rp0,ovids,now)  -- (see py)
  local m=a.tunnel
  if (a['do']=='server' or a['do']=='restart') and m~=nil and ovids[m] and rp0[m]==nil then
    local d=copy(prov.dorm)
    d[m]=now
    prov.dorm=d
  end
end

function M._home_member(model,r,country)  -- a member of the reserve has a server (OpenVPN: only hosts) there (see py)
  local srv={}
  for _,x in ipairs(model.servers or {}) do if type(x)=='table' and x.id~=nil then srv[x.id]=x end end
  for _,t in ipairs(model.tunnels or {}) do
    if contains(r.members,t.id) then
      for _,x in ipairs(t.servers or {}) do
        if srv[x]~=nil and Mo._srv_ok(srv[x]) and srv[x].country==country then return true end
      end
    end
  end
  for _,e in ipairs(model.openvpn or {}) do
    if type(e)=='table' and contains(r.members,e.id) and type(e.countries)=='table' and #e.countries==1 and e.countries[1]==country then return true end
  end
  return false
end

function M._held_model(model,s,c,r,hosts)  -- a13-149 (Codex r5 #5): the held country's servers of the reserve's WireGuard (see py)
  local h=Mo.hold_of(c)
  local hs=type(s.hold)=='table' and s.hold[c.id] or nil
  if h==nil or (type(hs)=='table' and num(hs.out)) then return model end
  local home=M._home_member(model,r,h.country)  -- one member with a server there is enough (Codex r8 #1, see py)
  local tun={}
  for i,t in ipairs(model.tunnels or {}) do
    if home and contains(r.members,t.id) then t=copy(t);t.countries={h.country} end
    tun[i]=t
  end
  local out=copy(model)
  out.tunnels=tun
  if type(model.openvpn)=='table' then
    local ents={}
    for i,e in ipairs(model.openvpn) do
      local h=type(e)=='table' and contains(r.members,e.id) and type(hosts)=='table' and hosts[e.id] or nil
      if h then
        for _,x in ipairs(e.servers or {}) do
          if type(x)=='table' and x.host==h and type(x.country)=='string' then e=copy(e);e.country=x.country;break end
        end
      end
      ents[i]=e
    end
    out.openvpn=ents
  end
  return out
end

function M._abroad(model,s,c,r,rp)  -- a13-150 F14 (see py)
  local out={}
  local h=Mo.hold_of(c)
  if h==nil or not M._home_member(model,r,h.country) then return out end
  for _,m in ipairs(r.members) do if (type(rp[m])=='table' and rp[m].ok or rp[m])==true and not hold_ok(model,s,c,m) then out[m]=true end end
  return out
end

function M._hold_act(act,c)  -- a13-148 (Codex 148 r3 #2): never the GL hand-over while a reserve waits for its retry (see py)
  if act['do']=='gl-restore' then return {['do']='none',code=act.code,channel=c.id,all_dead=true} end
  return act
end
function M._silent(s,c,dark,lit,f,ovids)  -- a13-146 (owner 20.12); a13-148 (Codex 147 r1 #1 / #4): mute marks + ovpn_silent of the current episode (see py)
  local since=dark-M.SILENT_BACK
  if num(lit) and lit==lit and lit>since then since=lit end
  local fa=type(s.failed_at)=='table' and s.failed_at or {}
  local mu=type(s.mute)=='table' and s.mute or {}
  local seen,n={},0
  local car=c.active
  local start=nil  -- a13-149 (Codex 149 r1 A1; r3 agent B4): the carrier's LAST failure up to the dark stamp (see py)
  if type(car)=='string' and type(fa[car])=='table' then
    for _,t in pairs(fa[car]) do if num(t) and t==t and t>=since and t<=dark and (start==nil or t>start) then start=t end end
  end
  if start==nil then start=dark end
  local function lo(m)
    if m==car then return since end
    return math.max(since,start)
  end
  for _,m in ipairs(c.members or {}) do
    local row=type(mu[m])=='table' and mu[m] or {}
    local still=type(fa[m])=='table' and fa[m] or {}
    for sid,t in pairs(row) do
      if type(sid)=='string' and sid~='' and num(t) and t==t and t>=lo(m) and still[sid]==t and not seen[sid] then seen[sid]=true;n=n+1 end
    end
    local pb=type(s.psil)=='table' and type(s.psil[m])=='table' and s.psil[m] or {}
    for sid,t in pairs(pb) do  -- a13-152: a bridge probe found it silent in this outage (see py)
      if type(sid)=='string' and sid~='' and num(t) and t==t and t>=lo(m) and not seen[sid] then seen[sid]=true;n=n+1 end
    end
  end
  local ff=type(f)=='table' and f or {}
  local sil=type(ff.ovpn_silent)=='table' and ff.ovpn_silent or {}
  local eps=type(s.walk_ep)=='table' and s.walk_ep or {}
  local ov={}
  for k,v in pairs(type(ovids)=='table' and ovids or {}) do  -- a set {id=true} (the daemon) or a list (the replayed tests)
    if v==true and type(k)=='string' then ov[k]=true elseif type(v)=='string' then ov[v]=true end
  end
  for _,m in ipairs(c.members or {}) do
    local v,e=sil[m],eps[m]
    if ov[m] and type(v)=='table' and #v==2 and num(v[1]) and num(v[2]) and v[2]>=1 and num(e) and e==e and v[1]==e and e>=lo(m) then
      n=n+math.floor(v[2])
    end
  end
  return n
end

local function go_reserve(c,prov,tid,now,mode,pa,why,key,s,info)
  prov.on='reserve'
  prov.mode=mode
  prov.since=now
  prov.mdown=nil  -- a13-124 / Nano a124 X1
  prov.unc=nil
  prov.pa=pa
  if type(prov.rst)=='table' and type(prov.rst.fails)=='table' and prov.rst.fails[tid]~=nil then prov.rst.fails[tid]=0 end  -- a13-149 (Codex 149 r2 A1/A2, see py)
  if num(prov.dark) then prov.dark0=prov.dark end  -- a13-148 (Codex 148 r1 #2): kept until the move commits (see py)
  prov.try_to=tid  -- a13-148 (Codex 148 r2 #4, see py)
  prov.dark=nil
  M._unclaim(s)
  local kw={}
  if info~=nil then
    kw.tried=(T(info.tried_wg) and info.tried_wg or 0)+(T(info.tried_ovpn) and info.tried_ovpn or 0)
    kw.seconds=info.seconds
  end
  return tier_act(c,tid,'reserve',key,why,kw)
end

-- critic -111 M2: the main tier's verdicts travel with the act the provider level returns (see py _carry)
local function carry(out,act)
  if out==act or type(out)~='table' then return out end
  local o=copy(out)
  for _,k in ipairs({'dead_now','resolved'}) do
    if T(act[k]) and o[k]==nil then o[k]=act[k] end
  end
  return o
end

local PREF_HOLD=3600  -- a13-120: see py ov_provctl.PREF_HOLD / _prefer_reserve (the PREFERRED reserve provider)
local function prefer_reserve(model,c,r,s,prov,rp,rst,now,ccfg,pc,carrier,hosts)
  if type(prov.rst)=='table' then rst=prov.rst end  -- the upkeep may have replaced the reserve tier state
  if num(prov.since) and now-prov.since<ccfg.hold then return nil end
  if num(prov.pref_hold) and 0<=now-prov.pref_hold and now-prov.pref_hold<PREF_HOLD then return nil end
  local after=pc.provider_return_after
  if num(prov.pref_back) and 0<=now-prov.pref_back and now-prov.pref_back<2*after then return nil end
  local live=reserve_live(model,c,r,prov,rp,rst,s,now)
  if live==nil then prov.pref_ok=nil;prov.pref_m=nil;return nil end
  local who=live..'|'..Ctl.standing(model,live,hosts)
  if not num(prov.pref_ok) or (prov.pref_m~=nil and prov.pref_m~=who) then prov.pref_ok=now end  -- a13-149 (Codex r5 #12, see py)
  prov.pref_m=who
  if now-prov.pref_ok<after then return nil end
  prov.pref_ok=nil
  local a=go_reserve(c,prov,live,now,'full',carrier,'prefer','OWN-PROVIDER-FAILOVER',s)
  prov.manual=true
  prov.pref_manual=true  -- the hold was set by the preference (Nano a121 X1, see py)
  a.from=carrier
  a.from_provider=Pv.primary_name(model)
  a.to_provider=r.provider
  return a
end

function M._claim(act)  -- a13-155: the next step is a login that first takes the account's session from a lane (see py)
  return act.carry==true and (act['do']=='server' or act['do']=='restart')
end

function M._unclaim(s)  -- a13-155: the reserve takes the LAN now, the claim is not made in this tick (see py)
  local ev={}
  for _,e in ipairs(type(s.ev)=='table' and s.ev or {}) do
    if e.step~='claim' then ev[#ev+1]=e end
  end
  s.ev=ev
end

local function on_primary(model,c,r,s,prov,act,P,pp,rp,rst,rcfg,fp,fr,now,ccfg,cfgd,pc,need,ovids,man)
  local carrier=c.active
  if act['do']=='gl-restore' and prov.said566==nil then
    act={['do']='none',code=act.code,channel=c.id,all_dead=true}
  end
  if man~=nil and man.tier=='reserve' then
    local tid=contains(r.members,man.tunnel) and man.tunnel or nil
    local ans=tid~=nil and rans(rp,rst,tid)  -- a13-137 F3; a13-149 r3: an old miss never refuses the owner (see py)
    if ans and hold_ok(model,s,c,tid) then
      local a=go_reserve(c,prov,tid,now,'manual',carrier,'owner','OWN-PROVIDER-FAILOVER',s)
      prov.manual=true
      prov.mdown=nil
      return a,s
    end
    -- a13-124: once per episode (see py)
    local far=tid
    if ans then far=tid..'|hold' end  -- a13-150 F17: it answers from outside the held country (see py)
    if prov.mdown~=far then
      prov.mdown=far
      if ans then ev(s,'OWN-PROVIDER-RESERVE-HOLD',{country=(Mo.hold_of(c) or {}).country,why='hold'})
      else ev(s,'OWN-PROVIDER-RESERVE-DOWN',{tunnel=tid,why='manual'}) end
    end
  elseif prov.mdown~=nil then
    prov.mdown=nil
  end
  local dark=act['do']~='switch' and is_dead(s,carrier,need)
  if dark then
    if not num(prov.dark) then prov.dark=now end
  elseif prov.dark~=nil and rans(pp,s,carrier) then prov.dark=nil;prov.lit=now end  -- a13-146 (Codex r1 M1); a13-149 (self-audit A1): only a fresh active answer ends the outage (see py)
  if not dark and prov.said566~=nil and rans(pp,s,carrier) then prov.said566=nil end  -- a13-149 (Codex r5 #7); a13-150 F6 (see py)
  local back=(prov.ret or {}).back
  if dark and num(back) and 0<=now-back and now-back<=ccfg.return_flap and not T(man) then
    local live=reserve_live(model,c,r,prov,rp,rst,s,now)
    local cur=(prov.ret or {}).after
    prov.ret={after=flap_after(cur,ccfg,pc.provider_return_after)}
    if live~=nil and not M._bwait(prov,live,now) then
      local a=go_reserve(c,prov,live,now,'full',carrier,'flap','OWN-PROVIDER-RETURN-FLAP',s)
      a.after=prov.ret.after
      return a,s
    end
    prov.ret.flap=now
  end
  if prov.dark==nil then prov.ret.flap=nil end  -- a13-149 (self-audit A1, see py)
  if num(back) and not dark and now-back>=ccfg.return_reset then prov.ret={} end
  if r.prefer==true and not dark and not T(man) and (act['do']=='none' or act.optional==true) then  -- a13-120: the PREFERRED reserve provider (see py)
    if act.optional==true then  -- on COPIES, only the fresh reserve tier state stays (Nano a121 X3, see py)
      local tmp,ts=deepcopy(prov),deepcopy(s)
      maintain(model,c,r,ts,tmp,rp,rst,rcfg,fr,now,ovids)
      if type(tmp.rst)=='table' then prov.rst=tmp.rst end
    end
    local pa2=prefer_reserve(model,c,r,s,prov,rp,rst,now,ccfg,pc,carrier,(fp or {}).ovpn_host)
    if pa2~=nil then return pa2,s end
  end
  local waited={}
  if num(prov.dark) then waited=M._unconfirmed(model,prov,r,rp,now,(fp or {}).ovpn_host) else prov.unc=nil end  -- a13-149 (audit A1, see py)
  local ex,info=false,nil
  if dark and act['do']~='switch' then ex,info=exhausted(P,s,fp,now,ccfg) end
  local flap_dark=dark and num((prov.ret or {}).flap)
  if ex or flap_dark then
    local ep
    if info~=nil and info.ep~=nil then ep=info.ep else ep=prov.ep end
    if ex and prov.said~=ep then
      prov.said=ep
      prov.said_t=now
      prov.ep=ep
      ev(s,'OWN-PROVIDER-EXHAUSTED',{tried_wg=info.tried_wg,tried_ovpn=info.tried_ovpn,seconds=info.seconds,why=info.why,
        provider=Pv.primary_name(model)})
    end
    local live=reserve_live(model,c,r,prov,rp,rst,s,now)
    if live==nil and act['do']=='gl-restore' then  -- a13-149 r3: a reserve that answers now never lets the LAN go to GL (see py)
      for _,m in ipairs(r.members) do if rans(rp,rst,m) and hold_ok(model,s,c,m) then return M._hold_act(act,c),s end end  -- r4 (see py)
    end
    if live==nil then  -- a13-148 (Codex 148 r3 #2): an answering reserve waits for its retry - no GL, no 573 (see py)
      for _,m in ipairs(r.members) do if M._bwait(prov,m,now) and tier_ok(rp,rst,m) and hold_ok(model,s,c,m) then return M._hold_act(act,c),s end end
    end
    local far=M._abroad(model,s,c,r,rp)
    local stay,wait=false,false  -- a13-149 (audit A1 / A2): kept out by the held country / still waited for; a held OpenVPN member is no answer (see py)
    for _,m in ipairs(r.members) do
      if far[m]==nil then
        if waited[m]~=nil then
          if waited[m]<M.UNCONF_WAIT then stay=true;wait=true end
        elseif ok_now(rp,rst,m) and not (type(rp[m])=='table' and T(rp[m].held)) and not hold_ok(model,s,c,m) then stay=true end
      end
    end
    if live==nil and stay then
      if prov.said573~=ep then
        prov.said573=ep
        -- a13-142 F2: why=hold (the held country) | unconfirmed (no fresh site «yes» of an answering reserve) (see py)
        local h=Mo.hold_of(c)
        local held=h~=nil
        if held then
          for _,m in ipairs(r.members) do if ok_now(rp,rst,m) and hold_ok(model,s,c,m) then held=false end end
        end
        ev(s,'OWN-PROVIDER-RESERVE-HOLD',{country=(h or {}).country,why=held and 'hold' or 'unconfirmed'})
      end
      return wait and M._hold_act(act,c) or act,s  -- Codex r5 #7 (see py)
    end
    if live~=nil and flap_dark then  -- a13-149 r3 (Codex golden #4 / agent A2; r4 #2: also once exhausted): a delayed return flap is 564 (see py)
      local a=go_reserve(c,prov,live,now,'full',carrier,'flap','OWN-PROVIDER-RETURN-FLAP',s)
      a.after=(prov.ret or {}).after
      return a,s
    end
    if live~=nil then
      local why=(prov.said566~=nil and prov.said566==ep) and 'test' or 'walk'
      local a=go_reserve(c,prov,live,now,'full',carrier,why,'OWN-PROVIDER-FAILOVER',s,info)
      a['from']=carrier
      a.from_provider=Pv.primary_name(model)
      a.to_provider=r.provider
      return a,s
    end
    local ra=up_list(prov,r)[1]
    rst=M._next_round(prov,r,rst,now)
    local rp0=rp
    if next(waited)~=nil or next(far)~=nil then
      rp=copy(rp)
      for m in pairs(waited) do rp[m]={ok=false} end
      for m in pairs(far) do rp[m]={ok=false} end
    end
    rp,fr=M._dormant(prov,r,rp,rst,fr,Ctl._cfg_of(rcfg).fails_needed,now,ra,ovids)
    local a,rs=rwalk(model,r,prov,rst,rp,now,rcfg,fr,nil,ra)
    M._dorm_turn(prov,a,rp0,ovids,now)
    if a['do']=='switch' and not hold_ok(model,s,c,a.tunnel) then a={['do']='none'} end  -- a13-150 F12 (see py)
    if a['do']=='switch' and tier_ok(rp,rs,a.tunnel) and not M._bwait(prov,a.tunnel,now) then  -- a13-137 F3; a13-148
      local t
      if not flap_dark then t=go_reserve(c,prov,a.tunnel,now,'full',carrier,'walk','OWN-PROVIDER-FAILOVER',s,info)
      else  -- a13-149 r3: the delayed flap (see py)
        t=go_reserve(c,prov,a.tunnel,now,'full',carrier,'flap','OWN-PROVIDER-RETURN-FLAP',s)
        t.after=(prov.ret or {}).after
      end
      prov.up={a.tunnel}
      return t,s
    end
    local rex=exhausted(reserve_view(model,ra),rs,fr,now,rcfg)
    if rex and ex and prov.said566~=ep then
      prov.said566=ep
      ev(s,'OWN-PROVIDER-ALL-DEAD',{provider=r.provider})
    end
    local d=a['do']
    if d=='server' or d=='restart' or d=='switch' then
      if d=='switch' then
        local b=copy(a)
        b['do']='keep';b.up={a.tunnel};b.code=C('OWN-PROVIDER-RESERVE-DOWN');b.why='walk'
        prov.up={a.tunnel}
        return b,s
      end
      return session_guard(model,r,prov,a,ovids,s),s
    end
    return act,s
  end
  local claim=M._claim(act)
  if dark and pc.provider_bridge==1 and ccfg.bridge=='on' and num(prov.dark) and auto_ok(s,fp,now,ccfg,true) then  -- a13-149 r3 (Codex golden #11)  -- a13-148: a rolled-back bridge waits (see py)  -- G17 + a13-146 «мост сразу при молчании» (see py)
    local alld=true
    for _,m in ipairs(c.members or {}) do if not (is_dead(s,m,need) or (claim and m==act.tunnel) or (type(pp[m])=='table' and pp[m].held==true)) then alld=false end end  -- a13-155 / 156 (see py)
    if alld then
      local dk=prov.dark
      local quiet=pc.provider_bridge_silent==1 and M._silent(s,c,dk,prov.lit,fp,ovids) or 0
      if now-dk>=pc.provider_bridge_after or quiet>=M.SILENT_N or (claim and pc.provider_bridge_silent==1) then
        local live=reserve_live(model,c,r,prov,rp,rst,s,now)
        if live~=nil and not M._bwait(prov,live,now) then  -- a13-148 (see py)
          local late=now-dk>=pc.provider_bridge_after
          local why=late and 'bridge' or (quiet>=M.SILENT_N and 'silent' or 'login')
          local a=go_reserve(c,prov,live,now,'bridge',carrier,why,'OWN-PROVIDER-BRIDGE',s)
          a.seconds=trunc(now-dk)
          if why=='silent' then a.silent=quiet end
          return a,s
        end
        local up=up_list(prov,r)
        local quit=(waited[up[1]] or 0)>=M.UNCONF_WAIT
        local far=not quit and up[1]~=nil and M._abroad(model,s,c,r,rp)[up[1]]==true  -- a13-150 (review 2, R2-2, see py)
        local own=quit or (far and M._home_member(model,{members={up[1]}},Mo.hold_of(c).country))
        if live==nil and (quit or far) and (quit or not own) then  -- a13-150 F8 (see py)
          local wg={}
          for _,x in ipairs(r.members) do if not ovids[x] then wg[#wg+1]=x end end
          local kb=M._keep_back(prov,c,up,wg,ovids,true)  -- Codex 150 r1 B1, r3 A2
          if kb~=nil then return kb,s end
        end
        if live==nil and own then
          local rp2=copy(rp);rp2[up[1]]={ok=false}
          local a=rwalk(model,r,prov,rst,rp2,now,rcfg,fr,up,up[1])
          if a['do']=='server' or a['do']=='restart' then a=copy(session_guard(model,r,prov,a,ovids,s));a.behind=true;return a,s end
          return act,s
        end
      end
    end
  end
  if act['do']=='gl-restore' and dark then  -- a13-148 (Codex 148 r4 #1); a13-149 r3: any answering reserve holds GL (see py)
    for _,m in ipairs(r.members) do if rans(rp,rst,m) and hold_ok(model,s,c,m) then return M._hold_act(act,c),s end end  -- r4 (see py)
  end
  local lossy=(act['do']=='none' and act.lossy==carrier)
    or (claim and (act.signal=='OWN-QUALITY-FAIL' or (type(act.leave)=='string' and act.leave~='')))  -- a13-155 (see py)
  if lossy and not dark and not T(man) and auto_ok(s,fp,now,ccfg,true) then  -- a13-154: heavy loss, nothing to change to (see py)
    local live=reserve_live(model,c,r,prov,rp,rst,s,now)
    if live~=nil then
      local a=go_reserve(c,prov,live,now,'full',carrier,'loss','OWN-PROVIDER-FAILOVER',s)
      a['from']=carrier;a.from_provider=Pv.primary_name(model);a.to_provider=r.provider;a.signal='OWN-QUALITY-FAIL'
      return a,s
    end
  end
  if act['do']~='none' then return act,s end
  if man~=nil and not dark and man.tunnel~=nil and M._abroad(model,s,c,r,rp)[man.tunnel] and contains(up_list(prov,r),man.tunnel)
    and M._home_member(model,{members={man.tunnel}},Mo.hold_of(c).country) then  -- a13-150 F17 (see py)
    local up=up_list(prov,r)
    local rp2=copy(rp);rp2[man.tunnel]={ok=false}
    local a=rwalk(model,r,prov,rst,rp2,now,rcfg,fr,up,up[1])
    if a['do']=='server' or a['do']=='restart' then a=copy(session_guard(model,r,prov,a,ovids,s));a.behind=true;return a,s end
    return act,s
  end
  if man~=nil and not dark and contains(r.members,man.tunnel) and not ovids[man.tunnel] and not contains(up_list(prov,r),man.tunnel) then
    local kb=M._keep_back(prov,c,up_list(prov,r),{man.tunnel},ovids,true)  -- a13-150 (review 2, R2-8, see py)
    if kb~=nil then return kb,s end
  end
  local m=maintain(model,c,r,s,prov,rp,rst,rcfg,fr,now,ovids)
  if m~=nil then return m,s end
  return act,s
end

local function on_reserve(model,c,r,s,prov,act,P,pa,pp,rp,rst,rcfg,fp,fr,now,ccfg,cfgd,pc,need,ovids,man)
  if prov.pref_manual and r.prefer~=true then prov.manual=nil;prov.pref_manual=nil end  -- Nano a121 X1: the preference was switched off - its hold ends (see py)
  local ra=c.active
  local rcf=Ctl._cfg_of(rcfg)
  local function since() if prov.since==nil then return now end return prov.since end
  if tier_ok(rp,rst,ra) then prov.said566=nil end  -- a13-149 (Codex r5 #7, see py)
  if act['do']=='gl-restore' and prov.said566==nil then act={['do']='none',code=act.code,channel=c.id,all_dead=true} end  -- Fable P3 (see py)
  if act['do']=='switch' and contains(c.members,act.tunnel) then
    local s0={}
    for k,v in pairs(s) do if k~='prov' then s0[k]=v end end
    local s2=Ctl.after(s0,act,true,now,cfgd,P)
    s2.prov=prov
    if T(s.ev) then s2.ev=s.ev elseif not T(s2.ev) then s2.ev={} end
    s=s2
    prov.pa=act.tunnel
    pa=act.tunnel
    act={['do']='none',code=act.code,channel=c.id,behind=true}
  elseif act['do']=='server' or act['do']=='restart' then act=copy(act);act.behind=true end  -- a13-150 F3: in every mode (see py)
  if man~=nil and man.tier=='reserve' and man.tunnel==ra and not T(prov.manual) then prov.manual=true;prov.mode='manual' end  -- a13-150 (review 2, R2-6, see py)
  if man~=nil and man.tier=='primary' then
    local tid=man.tunnel
    if contains(c.members,tid) and tier_ok(pp,s,tid) then  -- a13-137 F3
      local a=tier_act(c,tid,'primary','OWN-PROVIDER-RETURN','owner',{seconds_on_reserve=trunc(now-since())})
      to_primary(prov,now)
      prov.pref_hold=now  -- a13-120: see py
      return a,s
    end
  end
  if not hold_ok(model,s,c,ra) then
    local back=M._home_pick(c,c.members or {},pp,s,pa)  -- trio R5 (see py _home_pick)
    ev(s,'OWN-PROVIDER-RESERVE-HOLD',{country=(Mo.hold_of(c) or {}).country})
    local a=tier_act(c,back,'primary','OWN-PROVIDER-RETURN','hold',{forced=not tier_ok(pp,s,back) or nil})  -- a13-150 F10 (see py)
    to_primary(prov,now,not tier_ok(pp,s,back))  -- a13-148 (Codex 148 r1 #7, see py)
    return a,s
  end
  -- one connection: while its carrier answered (the previous tick) nothing else of the reserve is walked (see py)
  local rf=type(rst.fails)=='table' and rst.fails[ra] or nil
  local prev_dead=type(rf)=='number' and rf>=rcf.fails_needed
  local rmems=nil
  if not prev_dead and toint(r.sessions or 1)<2 then rmems={ra} end
  rst=M._next_round(prov,r,rst,now)
  local rp0=rp
  if prev_dead then  -- a13-150 F14 (see py)
    rp=copy(rp)
    for m in pairs(M._abroad(model,s,c,r,rp)) do rp[m]={ok=false} end
  end
  if rmems==nil then rp,fr=M._dormant(prov,r,rp,rst,fr,rcf.fails_needed,now,ra,ovids) end
  local a_r,rs=rwalk(model,r,prov,rst,rp,now,rcfg,fr,rmems,ra)
  local dorm0=prov.dorm
  M._dorm_turn(prov,a_r,rp0,ovids,now)
  local rdead=is_dead(rs,ra,rcf.fails_needed)
  if rdead then
    local m=nil
    for _,x in ipairs(prim_first(c)) do
      if contains(c.members,x) and not Ctl._held_out(c,x) and ok_now(pp,s,x) and M._fresh_active(pp,x) then m=x;break end
    end
    if m~=nil then
      local a=tier_act(c,m,'primary','OWN-PROVIDER-RETURN','reserve_dead',{seconds_on_reserve=trunc(now-since())})
      to_primary(prov,now)
      prov.pref_back=now  -- a13-120: see py
      return a,s
    end
    if not T(prov.rdown) then
      prov.rdown=true
      ev(s,'OWN-PROVIDER-RESERVE-DOWN',{tunnel=ra,provider=r.provider})
    end
    local pex,pinfo=exhausted(P,s,fp,now,ccfg)
    local rex=exhausted(reserve_view(model,ra),rs,fr,now,rcfg)
    if pex and rex and prov.ep==nil then prov.ep=pinfo.ep or now end  -- Codex 150 r1 A2 (see py)
    local ep=prov.ep
    if pex and rex and prov.said566~=ep then
      prov.said566=ep
      ev(s,'OWN-PROVIDER-ALL-DEAD',{provider=r.provider})
    end
    local x=pp[pa] or {}  -- a13-155 (Codex 155 r3 #1): the member the LAN left answers only the probe without a login - it is asked here (see py)
    if act['do']~='gl-restore' and not M._claim(act) and x.ok==true and x.held==true and not Ctl._held_out(c,pa) then
      local a=Ctl._carry_held(model,{['do']='switch',code=C('OWN-CHANNEL-SWITCH'),channel=c.id,tunnel=pa},s,pp,now,ccfg,fp)
      if M._claim(a) then act=a end
    end
    if M._claim(act) and a_r['do']~='switch' then
      prov.dorm=dorm0  -- (Codex 155 r4 #1) the reserve's own login does not run in this tick (see py)
      return act,s
    end
    if a_r['do']=='switch' and not hold_ok(model,s,c,a_r.tunnel) then a_r={['do']='none'} end  -- a13-150 F12 (see py)
    if a_r['do']=='switch' then
      local g=session_guard(model,r,prov,copy(a_r),ovids,s)
      local o=copy(g);o.tier='reserve'
      return o,s
    end
    if a_r['do']=='server' or a_r['do']=='restart' then return session_guard(model,r,prov,a_r,ovids,s),s end
    return act,s
  end
  prov.rdown=nil
  if act['do']=='gl-restore' then act={['do']='none',code=act.code,channel=c.id,all_dead=true} end  -- a13-148 (Codex 148 r4 #2, see py)
  if M._claim(act) then act={['do']='none',code=C('OWN-PLAN-NOOP'),channel=c.id} end  -- a13-155 (Codex 155 r3 #3, see py)
  local function carried(a)  -- a13-143 B: the main pair's «all dead» behind a LIVE reserve is no LAN outage (see py)
    if rp[ra]~=nil and a['do']=='none' and a.all_dead==true then local b=copy(a);b.carried=true;return b end  -- only with a probe of ra (see py)
    return a
  end
  if T(prov.manual) then return carried(act),s end
  if type(rp[ra])=='table' and rp[ra].force=='OWN-QUALITY-FAIL' and auto_ok(s,fp,now,ccfg,true) then
    for _,m in ipairs(prim_first(c)) do  -- a13-156: the reserve loses most of the traffic, a steady main member takes the LAN now (see py)
      local x=(s.stats or {})[m] or {}
      local ok0=num(x.ok_since) and math.max(x.ok_since,since()) or nil
      if contains(c.members,m) and not Ctl._held_out(c,m) and ok_now(pp,s,m) and M._fresh_active(pp,m) and Ctl._fresh_yes(pp[m]) and ok0~=nil and now-ok0>=ccfg.bridge_confirm then
        local a=tier_act(c,m,'primary','OWN-PROVIDER-RETURN','loss',{seconds_on_reserve=trunc(now-since()),stable_s=trunc(now-ok0)})
        a.from=ra;a.signal='OWN-QUALITY-FAIL'
        local r0=type(prov.ret)=='table' and prov.ret or {}
        to_primary(prov,now)
        prov.ret={after=(num(r0.after) and r0.after>0) and r0.after or pc.provider_return_after,back=now}
        return a,s
      end
    end
  end
  if prov.mode=='bridge' then
    for _,m in ipairs(prim_first(c)) do
      local x=(s.stats or {})[m] or {}
      if contains(c.members,m) and not Ctl._held_out(c,m) and ok_now(pp,s,m) and M._fresh_active(pp,m) and num(x.ok_since) and now-x.ok_since>=ccfg.bridge_confirm then
        local a=tier_act(c,m,'primary','OWN-PROVIDER-RETURN','bridge',{seconds_on_reserve=trunc(now-since())})
        to_primary(prov,now)
        local r0=type(prov.ret)=='table' and prov.ret or {}  -- a13-146 (Codex r1 M2; see py)
        prov.ret={after=(num(r0.after) and r0.after>0) and r0.after or pc.provider_return_after,back=now}
        return a,s
      end
    end
    if act['do']=='none' then
      local ex,info=exhausted(P,s,fp,now,ccfg)
      if ex then
        local ep
        if info.ep~=nil then ep=info.ep else ep=prov.ep end
        if prov.said~=ep then
          prov.said=ep
          prov.said_t=now
          prov.ep=ep
          ev(s,'OWN-PROVIDER-EXHAUSTED',{tried_wg=info.tried_wg,tried_ovpn=info.tried_ovpn,seconds=info.seconds,why=info.why,
            provider=Pv.primary_name(model)})
        end
        prov.mode='full'
        ev(s,'OWN-PROVIDER-FAILOVER',{why='from-bridge',to=ra,to_provider=r.provider,from_provider=Pv.primary_name(model)})
      end
    end
    return carried(act),s
  end
  local after=(prov.ret or {}).after
  if not (num(after) and after>0) then after=pc.provider_return_after end
  if now-since()>=ccfg.hold then
    for _,m in ipairs(prim_first(c)) do
      local x=(s.stats or {})[m] or {}
      local ok0=num(x.ok_since) and math.max(x.ok_since,since()) or nil  -- a13-155: from the LAN's leave on (see py)
      if contains(c.members,m) and not Ctl._held_out(c,m) and ok_now(pp,s,m) and M._fresh_active(pp,m) and ok0~=nil and now-ok0>=after then
        local a=tier_act(c,m,'primary','OWN-PROVIDER-RETURN','steady',{seconds_on_reserve=trunc(now-since()),stable_s=trunc(now-ok0)})
        to_primary(prov,now)
        prov.ret={after=after,back=now}
        return a,s
      end
    end
  end
  if act['do']=='gl-restore' then act={['do']='none',code=act.code,channel=c.id,all_dead=true} end
  if act['do']~='none' then return act,s end
  if (a_r['do']=='server' or a_r['do']=='restart') and (a_r.tunnel==ra or toint(r.sessions or 1)>=2) then  -- Fable P7 (see py)
    local g=session_guard(model,r,copy(prov),copy(a_r),ovids,{ev={}})
    local hit=false
    for _,x in ipairs(g.down or {}) do if ok_now(rp,rs,x) then hit=true end end
    if not hit then return session_guard(model,r,prov,a_r,ovids,s),s end
  end
  return carried(act),s
end

function M.decide_providers(model,st,probes,now,cfg,wan,facts)
  local cfgd=type(cfg)=='table' and cfg or {}
  local ccfg=Ctl._cfg_of(cfgd)
  local pc=Pv.cfg_of(cfgd)
  local f=type(facts)=='table' and facts or {}
  probes=type(probes)=='table' and probes or {}
  st=type(st)=='table' and st or {}
  local c=pair_of(model)
  local r=(c~=nil and type(c.reserve)=='table') and c.reserve or nil
  if r~=nil and not T(r.members) then r=nil end
  local prov=prov_of(st)
  local st0={}
  for k,v in pairs(st) do if k~='prov' then st0[k]=v end end
  if c==nil or (r==nil and prov.on=='primary') then
    local act,s=Ctl.decide(r==nil and model or primary_view(model),st0,probes,now,cfgd,wan,f)
    return act,s
  end
  local rmem=list((r or {}).members)
  local pmem=list(c.members)
  local need=ccfg.fails_needed
  local on=prov.on
  if contains(rmem,c.active) and on~='reserve' then  -- critic -111 C1 (see py)
    prov.on='reserve';prov.mode=prov.mode or 'full';prov.pa=c.primary
    if type(prov.ret)=='table' then prov.ret.back=nil end  -- a13-148 (Codex 147 r1 #2): a move back that did not commit (see py)
    prov.dark0=nil;prov.bfail=nil;prov.try_to=nil
    if not num(prov.since) then prov.since=now end
    on='reserve'
  elseif on=='reserve' and r~=nil and pc.provider_failover==1 and not contains(rmem,c.active) then
    local since0=num(prov.since) and prov.since or now
    local d0=prov.dark0  -- a13-148 (Codex 148 r1 #2): the outage start comes back, the next bridge waits BRIDGE_RETRY s (see py)
    prov.dark0=nil
    if num(d0) then prov.dark=d0 end
    local tt=prov.try_to
    prov.try_to=nil
    local bf={}
    if type(prov.bfail)=='table' then
      for k,v in pairs(prov.bfail) do if num(v) and now-v>=0 and now-v<M.BRIDGE_RETRY then bf[k]=v end end
    end
    if type(tt)=='string' then bf[tt]=now end  -- Codex 148 r3 #1: per member (see py)
    if next(bf)~=nil then prov.bfail=bf else prov.bfail=nil end
    to_primary(prov,now,true)  -- critic -111 H3 (see py); a13-148: no recovery - the evidence stays
    if r.prefer==true then  -- Nano a121 X2: a move that did not commit is tried again after twice the window; the owner's own move back waits PREF_HOLD
      if type(tt)=='string' and now-since0>=0 and now-since0<120 then prov.pref_back=now else prov.pref_hold=now end
    end
    on='primary'
  elseif on=='reserve' and contains(rmem,c.active) then  -- a13-148 (Codex 148 r1 #2): the move committed (see py)
    prov.dark0=nil;prov.bfail=nil;prov.try_to=nil
  end
  if on=='reserve' and contains(rmem,c.active) and
    (tonumber(((type(prov.rst)=='table' and type(prov.rst.fails)=='table') and prov.rst.fails or {})[c.active]) or 0)<need then
    local p2={}  -- a13-155 (Codex 155-01): while the reserve carries, a member that needs a lane's session is no way (see py)
    for k,v in pairs(probes) do
      if contains(pmem,k) and type(v)=='table' and v.held==true then
        local x={}
        for k2,v2 in pairs(v) do x[k2]=v2 end
        x.ok=false
        v=x
      end
      p2[k]=v
    end
    probes=p2
  end
  local pa
  if on=='reserve' and contains(pmem,prov.pa) then pa=prov.pa
  elseif contains(pmem,c.active) then pa=c.active
  else pa=c.primary end
  local P=primary_view(model,pa)
  local pp={}
  for k,v in pairs(probes) do if contains(pmem,k) then pp[k]=v end end
  local fp=facts_tier(f,pmem,rmem)
  if on=='primary' and r~=nil and pc.provider_failover==1 and pc.provider_bridge==1 and pc.provider_bridge_silent==1 and ccfg.bridge=='on' and wan~=false then
    local rq={}  -- a13-154 (see py)
    for k,v in pairs(probes) do if contains(rmem,k) then rq[k]=v end end
    fp.reserve_live=reserve_live(model,c,r,prov,rq,prov.rst or {},st0,now)~=nil
  end
  local pall={}  -- every probe but the reserve's: decide() counts the lane tunnels too (see py)
  for k,v in pairs(probes) do if not contains(rmem,k) then pall[k]=v end end
  local act,s=Ctl.decide(P,st0,pall,now,cfgd,wan,fp)
  if prov.boot~=nil then
    local b=prov.boot
    prov.boot=nil
    local isd=type(b)=='table'
    local ex=nil  -- b.exhausted may be false (kept, like Python is not None)
    if isd then ex=b.exhausted end
    ev(s,'OWN-PROVIDER-RESTORED',{was=isd and b.was or nil,exhausted=ex})
  end
  s.prov=prov
  if on=='reserve' and (r==nil or pc.provider_failover==0 or not contains(rmem,c.active)) then
    local back=M._home_pick(c,pmem,pp,s,pa)  -- trio R5 (see py _home_pick)
    local kw={forced=not tier_ok(pp,s,back) or nil}  -- a13-150 F10 (see py)
    if pc.provider_failover==0 or r==nil then kw.down=up_list(prov,r or {}) end
    local a=tier_act(c,back,'primary','OWN-PROVIDER-FAILOVER-OFF','owner',kw)
    to_primary(prov,now,not tier_ok(pp,s,back))  -- a13-148: a recovery only when that member answers (see py)
    if r==nil or pc.provider_failover==0 then
      prov.up=nil
      prov.swap=nil
    end
    return a,s
  end
  if r==nil or pc.provider_failover==0 then
    prov.rst=nil
    if not T(prov.up) and on=='primary' and not num(prov.said) and not num(prov.said566) then s.prov=nil end  -- Fable L1 (see py)
    return act,s
  end
  if wan==false then prov.unc=nil end  -- a13-149 (audit A1)
  if wan==false then
    if on=='primary' and num(prov.said_t) and 0<=now-prov.said_t and now-prov.said_t<=M.WAN_GRACE then
      ev(s,'OWN-WAN-FAIL-WITHDRAWN',{provider=1,code561=C('OWN-PROVIDER-EXHAUSTED')})
      prov.said=nil
      prov.said_t=nil
    end
    if type(prov.rst)=='table' then  -- a13-150 (Codex r5 R1): the reserve's own state passes through the outage too (see py)
      local rp={}
      for k,v in pairs(probes) do if contains(rmem,k) then rp[k]=v end end
      rwalk(model,r,prov,prov.rst,rp,now,cfg_tier(cfgd,num(r.sessions) and r.sessions or 1),{},nil,nil,false)
    end
    return act,s
  end
  if st0.wan=='down' and s.wan~='down' then prov.said566=nil end  -- a13-150 F6 (see py)
  if on=='primary' and st0.wan=='down' and s.wan~='down' and prov.dark~=nil then prov.dark=nil;prov.lit=now end  -- a13-149 (self-audit A1): the WAN is back (see py)
  if act.code==C('OWN-TICK-LATE') then return act,s end
  local sessions=T(r.sessions) and toint(r.sessions) or 1
  local rcfg=cfg_tier(cfgd,sessions)
  local rst=prov.rst
  local rp={}
  for k,v in pairs(probes) do if contains(rmem,k) then rp[k]=v end end
  local fr=facts_tier(type(f.reserve)=='table' and f.reserve or {},rmem,pmem)
  for _,k in ipairs({'late','no_penalty','jumped'}) do if fr[k]==nil then fr[k]=f[k] end end  -- a13-150 (Codex r5 R2, see py)
  local ovids=ovpn_ids(model)
  local mraw=type(f.manual)=='table' and f.manual or nil
  local man=nil
  if mraw~=nil and mraw.tier~=nil then man=mraw
  elseif mraw~=nil then  -- critic -111 H2: {channel: member} (see py)
    local mm=mraw[c.id]
    if mm~=nil and contains(rmem,mm) then man={tier='reserve',tunnel=mm} end
  end
  model=M._held_model(model,s,c,r,type(f.ovpn_host)=='table' and f.ovpn_host or nil)
  if on=='primary' then
    local out,s2=on_primary(model,c,r,s,prov,act,P,pp,rp,rst,rcfg,fp,fr,now,ccfg,cfgd,pc,need,ovids,man)
    return carry(out,act),s2
  end
  local out,s2=on_reserve(model,c,r,s,prov,act,P,pa,pp,rp,rst,rcfg,fp,fr,now,ccfg,cfgd,pc,need,ovids,man)
  return carry(out,act),s2
end

-- -- the daemon's bookkeeping of an executed action on the right tier's state -------------------------------------------------------
local function split(st)
  st=type(st)=='table' and st or {}
  local s={}
  for k,v in pairs(st) do if k~='prov' then s[k]=v end end
  return s,(type(st.prov)=='table') and deepcopy(st.prov) or nil
end
local function join(s,prov)
  if prov~=nil then s.prov=prov end
  return s
end
local function rtier(act,prov)
  return type(act)=='table' and act.tier=='reserve' and prov~=nil
end

function M.after_tier(st,act,ok,now,cfg,model)
  local s,prov=split(st)
  if rtier(act,prov) then
    prov.rst=Ctl.after(T(prov.rst) and prov.rst or {},act,ok,now,cfg_tier(cfg,1),T(model) and reserve_view(model) or nil)
    return join(s,prov)
  end
  return join(Ctl.after(s,act,ok,now,cfg,T(model) and primary_view(model) or nil),prov)
end

function M.start_pending_tier(st,act,now,cfg)
  local s,prov=split(st)
  if rtier(act,prov) then
    prov.rst=Ctl.start_pending(T(prov.rst) and prov.rst or {},act,now,cfg_tier(cfg,1))
    return join(s,prov)
  end
  return join(Ctl.start_pending(s,act,now,cfg),prov)
end

function M.resolve_pending_tier(st,tid,ok,now,cfg,tier)
  tier=tier or 'primary'
  local s,prov=split(st)
  if tier=='reserve' and prov~=nil then
    local rs,res=Ctl.resolve_pending(T(prov.rst) and prov.rst or {},tid,ok,now,cfg_tier(cfg,1))
    prov.rst=rs
    return join(s,prov),res
  end
  local s2,res=Ctl.resolve_pending(s,tid,ok,now,cfg)
  return join(s2,prov),res
end

function M.hold_pending_tier(st,tid,now,cfg,tier)  -- (d) see py
  local s,prov=split(st)
  if tier=='reserve' and prov~=nil then
    prov.rst=Ctl.hold_pending(prov.rst or {},tid,now,cfg_tier(cfg,1))
    return join(s,prov)
  end
  return join(Ctl.hold_pending(s,tid,now,cfg),prov)
end

function M.tier_of(model,tid)
  local c=pair_of(model)
  local r=(c~=nil and type(c.reserve)=='table') and c.reserve or {}
  for _,m in ipairs(r.members or {}) do if m==tid then return 'reserve' end end
  return 'primary'
end

function M.gen_of(st)  -- (see py)
  local pv=type(st)=='table' and type(st.prov)=='table' and st.prov or {}
  local g=type(pv.rst)=='table' and pv.rst.gen or nil
  return num(g) and g or 0
end

function M.walk_eps(st)
  st=type(st)=='table' and st or {}
  local out={}
  for k,v in pairs(type(st.walk_ep)=='table' and st.walk_ep or {}) do out[k]=v end
  local pv=type(st.prov)=='table' and st.prov or {}
  local rw=type(pv.rst)=='table' and pv.rst.walk_ep or nil
  for k,v in pairs(type(rw)=='table' and rw or {}) do if out[k]==nil then out[k]=v end end
  return out
end

function M.prune_tier(st,now,cfg)
  local s,prov=split(st)
  s=Ctl.prune(s,now,cfg)
  if prov~=nil and type(prov.rst)=='table' then
    prov.rst=Ctl.prune(prov.rst,now,cfg_tier(cfg,1))
  end
  return join(s,prov)
end

function M.ev_of(st)
  local s=type(st)=='table' and st or {}
  local out=list(s.ev)
  local pv=type(s.prov)=='table' and s.prov or {}
  for _,e in ipairs((pv.rst or {}).ev or {}) do
    local o=copy(e);o.tier='reserve'
    out[#out+1]=o
  end
  return out
end

function M.clear_ev(st)
  local s=type(st)=='table' and deepcopy(st) or {}
  s.ev={}
  local pv=type(s.prov)=='table' and s.prov or nil
  if pv~=nil and type(pv.rst)=='table' then pv.rst.ev={} end
  return s
end

-- -- (b) the lanes (see py): a lane whose flag «use the reserve» is on and whose own walk is over goes through the pair's kept reserve
-- tunnel (574); home (575) when its own member answered steadily return_after s ---------------------------------------------------
function M.lanes_view(model,st)
  local pv=(type(st)=='table' and type(st.prov)=='table') and st.prov or {}
  local ls=type(pv.lanes)=='table' and pv.lanes or {}
  local stray=false  -- Fable P1b: a lane left on a reserve member (see py)
  for _,c in ipairs(model.channels or {}) do
    if c.role=='lane' and #(c.members or {})>0 and not contains(c.members,c.active) then stray=true end
  end
  if not T(ls) and not stray then return model end
  local m=copy(model)
  local chans={}
  for _,c in ipairs(model.channels or {}) do
    local x=nil
    if c.role=='lane' then x=ls[c.id] end
    if type(x)~='table' and c.role=='lane' and #(c.members or {})>0 and not contains(c.members,c.active) then x={la=c.members[1]} end
    if type(x)=='table' and contains(c.members or {},x.la) then
      c=copy(c)
      c.active=x.la
      c.on=nil
    end
    chans[#chans+1]=c
  end
  m.channels=chans
  return m
end

local function lane_countries(model,c,lcfg)
  local h=Mo.hold_of(c)
  if h~=nil then return {h.country} end
  if lcfg.character~='stable' and lcfg.other_country==true then return nil end
  local out={}
  for _,tid in ipairs(c.members or {}) do
    local t=by_id(model.tunnels or {},tid)
    for _,cc in ipairs((t or {}).countries or {}) do
      if not contains(out,cc) then out[#out+1]=cc end
    end
    local srv=by_id(model.servers or {},(t or {}).active)
    if type(srv)=='table' and T(srv.country) and not contains(out,srv.country) then out[#out+1]=srv.country end
  end
  return out
end

local function lanes_put(st,pv,ls)
  local out=copy(st)
  local p2
  if type(pv)=='table' then p2=copy(pv) else p2={on='primary'} end
  if T(ls) then p2.lanes=ls else p2.lanes=nil end
  out.prov=p2
  return out
end

local function exit_country(model,tid,f)  -- a13-153 (see py _exit_country)
  local t=by_id(model.tunnels or {},tid)
  if t~=nil then
    local srv=by_id(model.servers or {},t.active)
    return type(srv)=='table' and srv.country or nil
  end
  local e=by_id(model.openvpn or {},tid)
  local h=type(f.ovpn_host)=='table' and f.ovpn_host[tid] or nil
  if h==nil then return nil end
  for _,x in ipairs((e or {}).servers or {}) do if type(x)=='table' and x.host==h then return x.country end end
  return nil
end
local function lane_need(lcf,ccfg)  -- a13-153 (see py _lane_need)
  local ch=lcf.character
  return math.max(ch=='fast' and 2 or 1,ccfg.fails_needed+(ch=='stable' and 1 or (ch=='fast' and -1 or 0)))
end

function M.decide_lane_reserve(model,st,probes,now,cfg,lanes_cfg,facts,wan)
  st=type(st)=='table' and st or {}
  probes=type(probes)=='table' and probes or {}
  local f=type(facts)=='table' and facts or {}
  local pc=Pv.cfg_of(type(cfg)=='table' and cfg or {})
  local ccfg=Ctl._cfg_of(cfg)
  local pv=type(st.prov)=='table' and st.prov or nil
  local ls=(pv~=nil and type(pv.lanes)=='table') and pv.lanes or {}
  local p=pair_of(model)
  local r=(p~=nil and type(p.reserve)=='table') and p.reserve or nil
  local rst=type((pv or {}).rst)=='table' and pv.rst or {}
  local lc=type(lanes_cfg)=='table' and lanes_cfg or {}
  local s=Ctl._st(st)
  local lanes={}
  for _,x in ipairs(model.channels or {}) do
    if type(x)=='table' and x.role=='lane' then lanes[#lanes+1]=x end
  end
  table.sort(lanes,function(a,b) return a.id<b.id end)
  for _,c in ipairs(lanes) do
    local cid=c.id
    local x=ls[cid]
    if x==nil and r~=nil and #(c.members or {})>0 and contains(r.members or {},c.active) then  -- Fable P1b (see py)
      x={la=c.members[1],since=now-ccfg.hold}
      ls[cid]=x
    end
    local setname=(c.targets or {}).set
    local lcf=(setname~=nil and lc[setname]) or {}
    if type(x)=='table' then
      -- on the reserve: home after return_after s of steady answers of its own member, at once when the reserve died / the flag or the
      -- failover went off / no reserve any more
      local own={}
      for _,m in ipairs(c.members or {}) do
        if lcf.other_protocol==true or m==x.la then own[#own+1]=m end
      end
      local ra=c.active
      local gone=(r==nil) or pc.provider_failover==0 or not Pv.lane_reserve(c) or not contains((r or {}).members or {},ra)
      local rf,counted=0,false  -- trio R4/R5: dead by the counted misses of the tier that walks it (see py)
      for _,x in ipairs({rst,s}) do
        local fx=type(x.fails)=='table' and x.fails or {}
        if fx[ra]~=nil then counted=true;rf=math.max(rf,tonumber(fx[ra]) or 0) end
      end
      local rdead=(not ok_now(probes,rst,ra)) and (not ok_now(probes,s,ra)) and not (type(probes[ra])=='table' and probes[ra].wait_sites)
        and ((counted and rf>=ccfg.fails_needed) or (type(probes[ra])=='table' and probes[ra].dead==true))  -- a13-137 R4-4 / Nano X1 (see py)
      local back=nil
      local ret=num(lcf.return_after) and lcf.return_after or 300
      local okm=type(x.ok)=='table' and x.ok or {}  -- Fable P1b: the lane's own answer window (see py)
      for _,m in ipairs(own) do
        local pm=probes[m]
        if type(pm)=='table' and pm.ok==true then
          local y=((s.stats or {})[m]) or {}  -- decide()'s answer window when it has one (see py)
          if okm[m]==nil then if num(y.ok_since) and y.ok_since<=now then okm[m]=y.ok_since else okm[m]=now end end
        else okm[m]=nil end
      end
      x.ok=okm
      ls[cid]=x
      for _,m in ipairs(own) do
        if num(okm[m]) and now-okm[m]>=ret and Ctl._fresh_answer(probes,m) then back=m;break end  -- a13-137 F3 (see py)
      end
      local forced=rdead and 'reserve_dead' or nil  -- a13-153: + the reserve took a server in a country this lane may not leave through (see py)
      if not rdead and not gone then
        local xc,okc=exit_country(model,ra,f),lane_countries(model,c,lcf)
        if okc~=nil and type(xc)=='string' and not contains(okc,xc) then forced='country' end
      end
      local why=nil
      if back~=nil then why='steady' elseif gone then why='off' else why=forced end  -- R11: 'off' = owner command, 'reserve_dead' = confirmed death
      -- Nano review X1 / X3 (see py): no judgement in a late tick / after a clock jump; the steady way home only after switch_hold
      local since=type(x.since)=='number' and x.since or now
      if why=='steady' and (f.late==true or f.no_penalty==true or now-since<ccfg.hold) then
        if gone then why='off' else why=forced end
      end
      if why~=nil and wan~=false then
        if back==nil then  -- a13-137 F3: a forced way home - a fresh own member first; R2-4: the ONE exception of the fresh rule (see py)
          for _,m in ipairs(own) do if tier_ok(probes,s,m) then back=m;break end end
        end
        ls[cid]=nil
        return {['do']='tier',channel=cid,tunnel=back or x.la,tier='primary',lane=true,
          code=C('OWN-LANE-RESERVE-BACK'),why=why,forced=back==nil or nil},lanes_put(st,pv,ls)
      end
    elseif not (r==nil or pc.provider_failover==0 or not Pv.lane_reserve(c) or wan==false or f.late==true) then
      local own
      if lcf.other_protocol==true then own=list(c.members) else own={c.active} end
      local vc=copy(c)
      vc.role='pair';vc.members=own;vc.primary=own[1]
      local view=copy(model)
      view.channels={vc}
      local ncfg=copy(ccfg);ncfg.fails_needed=lane_need(lcf,ccfg)  -- a13-153: the lane's own threshold
      local ex=exhausted(view,s,f,now,ncfg)
      if ex then
        local cc=lane_countries(model,c,lcf)
        for _,m in ipairs(up_list(pv or {},r)) do
          if (rst.pending or {})[m]==nil and (ok_now(probes,rst,m) or ok_now(probes,s,m)) and Ctl._fresh_answer(probes,m) then  -- a13-137 F3; a13-149 (Codex 149 r2 B1, see py)
            local xc=exit_country(model,m,f)  -- a13-153: + an OpenVPN member (see py)
            if cc==nil or (xc~=nil and contains(cc,xc)) then
              ls[cid]={la=c.active,since=now}
              return {['do']='tier',channel=cid,tunnel=m,tier='reserve',lane=true,code=C('OWN-LANE-RESERVE'),why='walk'},lanes_put(st,pv,ls)
            end
          end
        end
      end
    end
  end
  if T(ls) then return nil,lanes_put(st,pv,ls) end
  return nil,st
end

M._facts_tier=facts_tier  -- failfix tests (see py _facts_tier)
return M
